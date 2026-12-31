"""What the creator knows about difficulty, learned only from finished plays.

A small Bayesian logistic regression predicts whether a persona solves a word.
The features are ours (they follow the brief's persona table), but every weight
starts at zero, so each word looks 50/50 until plays say otherwise. We chose it over a neural model or an LLM's opinion because there
are only 24 outcomes a round, and because each weight can be read and argued with.
"""
from __future__ import annotations

import math

from pydantic import BaseModel, Field

from .models import HOME_TOPIC, PERSONAS, WORDS, Candidate, Play

FEATURES = (
    "bias", "sports_fan", "entertainment_fan", "current_affairs_fan",
    "home_topic", "in_headline", "home_and_headline", "oblique_clue", "everyday_word", "long_answer",
    "guessable",
)
PRIOR_PRECISION = 0.5  # pull towards zero; stops one odd game dominating
UNTRIED_WEIGHT = 0.5  # words left after giving up are weaker evidence than real misses
BAND = (5, 6)


class Idea(Candidate):
    """A candidate plus the facts the learner uses."""
    everyday: bool = False  # appears in lower case in the article, so not a name
    guessable: bool = False  # rated by the creator: gettable from general knowledge, without the news


class Observation(BaseModel):
    x: list[float]
    solved: bool
    weight: float = 1.0
    round: int


def features(idea: Idea, persona: str) -> list[float]:
    home = float(HOME_TOPIC[persona] == idea.topic)
    headline = float(idea.depth == "headline")
    return [
        1.0, *(float(persona == p) for p in PERSONAS), home, headline, home * headline,
        float(idea.style == "oblique"), float(idea.everyday), float(len(idea.answer) >= 7),
        float(idea.guessable),
    ]


def sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def band_probability(ps: list[float]) -> float:
    """P(5 or 6 solved), treating words as independent (Poisson binomial)."""
    dist = [1.0]
    for p in ps:
        nxt = [0.0] * (len(dist) + 1)
        for k, mass in enumerate(dist):
            nxt[k] += mass * (1 - p)
            nxt[k + 1] += mass * p
        dist = nxt
    return sum(dist[BAND[0]:BAND[1] + 1])


def band_distance(solved: int) -> int:
    return max(BAND[0] - solved, solved - BAND[1], 0)


class Learner(BaseModel):
    weights: list[float] = Field(default_factory=lambda: [0.0] * len(FEATURES))
    observations: list[Observation] = Field(default_factory=list)

    def predict(self, idea: Idea, persona: str) -> float:
        return sigmoid(sum(w * x for w, x in zip(self.weights, features(idea, persona))))

    def expected(self, ideas: list[Idea]) -> dict[str, float]:
        return {p: round(sum(self.predict(i, p) for i in ideas), 2) for p in PERSONAS}

    def brier(self, ideas: dict[str, Idea], plays: list[Play]) -> float:
        """Forecast error before learning from these plays. 0.25 is a coin flip."""
        errs = []
        for play in plays:
            solved = solved_words(play, ideas)
            errs += [(self.predict(i, play.persona) - (w in solved)) ** 2 for w, i in ideas.items()]
        return round(sum(errs) / len(errs), 3)

    def learn(self, ideas: dict[str, Idea], plays: list[Play], round_no: int) -> None:
        for play in plays:
            solved, tried = solved_words(play, ideas), {a.word for a in play.attempts}
            for word_id, idea in ideas.items():
                self.observations.append(Observation(
                    x=features(idea, play.persona), solved=word_id in solved, round=round_no,
                    weight=1.0 if word_id in tried else UNTRIED_WEIGHT,
                ))
        self._fit()

    def _fit(self) -> None:
        """Newton's method on the penalised likelihood, which has a single best answer."""
        n = len(FEATURES)
        w = [0.0] * n
        for _ in range(50):
            grad = [-PRIOR_PRECISION * wi for wi in w]
            curve = [[PRIOR_PRECISION * (i == j) for j in range(n)] for i in range(n)]
            for o in self.observations:
                p = sigmoid(sum(a * b for a, b in zip(w, o.x)))
                for i, xi in enumerate(o.x):
                    if xi:
                        grad[i] += o.weight * (o.solved - p) * xi
                        for j, xj in enumerate(o.x):
                            curve[i][j] += o.weight * p * (1 - p) * xi * xj
            move = solve(curve, grad)
            size = max(map(abs, move))
            w = [wi + m * min(1.0, 2.0 / max(size, 1e-12)) for wi, m in zip(w, move)]
            if size < 1e-8:
                break
        self.weights = [round(wi, 4) for wi in w]


def solve(a: list[list[float]], b: list[float]) -> list[float]:
    """Solve a x = b by elimination. a is symmetric with a positive diagonal added, so pivots are never zero."""
    n, m = len(b), [[*row, v] for row, v in zip(a, b)]
    for i in range(n):
        for r in range(i + 1, n):
            f = m[r][i] / m[i][i]
            m[r] = [x - f * y for x, y in zip(m[r], m[i])]
    x = [0.0] * n
    for i in reversed(range(n)):
        x[i] = (m[i][n] - sum(m[i][j] * x[j] for j in range(i + 1, n))) / m[i][i]
    return x


def solved_words(play: Play, ideas: dict[str, Idea]) -> set[str]:
    return {a.word for a in play.attempts if a.guess == ideas[a.word].answer}


def solve_table(ideas: list[Idea], learner: Learner) -> dict[str, list[float]]:
    """Each answer's solve chance per persona, worked out once because set_score runs thousands of times."""
    return {i.answer: [learner.predict(i, p) for p in PERSONAS] for i in ideas}


def set_score(ideas: list[Idea], table: dict[str, list[float]]) -> float:
    """How much we want these 8 words together.

    The first term is learned. The other two are fixed taste rules for a varied
    puzzle and are the same for the trained and untrained creator.
    """
    assert len(ideas) == WORDS
    fit = sum(math.log(max(1e-6, band_probability([table[i.answer][n] for i in ideas]))) for n in range(len(PERSONAS)))
    repeats = WORDS - len({i.article_id for i in ideas})
    missing = sum(max(0, 2 - sum(i.topic == t for i in ideas)) for t in HOME_TOPIC.values())
    return fit - 0.4 * repeats - 0.6 * missing
