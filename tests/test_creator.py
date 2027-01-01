import random

from crossword.creator import Change, Checks, ClueEdits, Creator, Playbook, RawIdea, leaks, to_idea
from crossword.learner import FEATURES, PRIOR_PRECISION, Idea, Learner, Observation, band_distance, band_probability, set_score, sigmoid, solve_table
from crossword.models import HOME_TOPIC, MISS_LIMIT, PERSONAS, Article, Attempt, Play

ART = Article(id="a", title="Rovers win final", url="http://x", published_date="2026-12-20", topic="sports",
              body="Keeper Dana Marlow saved a penalty as Rovers won.")


def idea(answer, topic="sports", depth="body", style="direct", everyday=False, art=None):
    return Idea(answer=answer, clue="some clue here", article_id=art or answer, topic=topic, depth=depth, style=style, everyday=everyday)


def test_code_checks_the_model():
    assert to_idea(RawIdea(article=0, answer="rovers", clue="They lifted the trophy", style="direct"), [ART]).depth == "headline"
    marlow = to_idea(RawIdea(article=0, answer="MARLOW", clue="Keeper who stopped a spot kick", style="direct"), [ART])
    assert marlow.depth == "body" and not marlow.everyday
    assert to_idea(RawIdea(article=0, answer="PENALTY", clue="Shot from twelve yards", style="direct"), [ART]).everyday
    assert to_idea(RawIdea(article=0, answer="UNITED", clue="They lifted the trophy", style="direct"), [ART]) is None
    assert to_idea(RawIdea(article=5, answer="ROVERS", clue="They lifted the trophy", style="direct"), [ART]) is None
    assert leaks("BUDGET", "He was budgeting for it") and not leaks("BUDGET", "Annual spending plan")
    assert leaks("WINNER", "She wins again") and not leaks("THEATRE", "Where the curtain rises")


def test_band_probability():
    assert abs(band_probability([1] * 5 + [0] * 3) - 1) < 1e-9
    assert abs(band_probability([0.5] * 8) - 84 / 256) < 1e-9


class FakeReflector:
    def __init__(self, change): self.change = change
    def json(self, *a, **k): return self.change


def change(**k):
    return Change(**{"action": "add_lesson", "text": "Prefer names readers saw in a headline", "evidence": "e", "prediction": "p",
                     "proof": [{"persona": "sports_fan", "word": "0A", "result": "missed"}], **k})


def plays(n): return [Play(persona=p, words_solved=n) for p in PERSONAS]


def test_bad_change_is_reverted_and_good_change_is_kept():
    ideas = {f"{i}A": idea(f"WORD{'ABCDEFGH'[i]}") for i in range(8)}
    c = Creator(FakeReflector(change()), Playbook())
    c.improve(ideas, plays(4), 1)
    assert len(c.book.lessons) == 1
    c.llm = FakeReflector(change(action="no_change", text=""))
    assert "reverted" in c.improve(ideas, plays(1), 2)["last_change"] and c.book.lessons == []
    c.llm = FakeReflector(change())
    c.improve(ideas, plays(3), 3)
    assert "kept" in c.improve(ideas, plays(5), 4)["last_change"]


def test_baseline_survives_a_revert():
    ideas = {f"{i}A": idea(f"WORD{'ABCDEFGH'[i]}") for i in range(8)}
    c = Creator(FakeReflector(change()), Playbook())
    for solved, verdict in ((5, "nothing"), (1, "reverted"), (2, "reverted")):  # 2 beats 1, but not the original 5
        assert verdict in c.improve(ideas, plays(solved), 1)["last_change"]


def test_made_up_evidence_voids_a_change():
    ideas = {f"{i}A": idea(f"WORD{'ABCDEFGH'[i]}") for i in range(8)}
    lie = [{"persona": "sports_fan", "word": "0A", "result": "solved"}]
    c = Creator(FakeReflector(change(proof=lie)), Playbook())
    assert "false evidence" in c.improve(ideas, plays(4), 1)["rejected_change"] and not c.book.lessons


def test_editor_silence_is_not_approval():
    class Silent:
        def json(self, *a, **k): return ClueEdits(edits=[])
    assert Creator(Silent(), Playbook())._edit([idea("MARLOW", art="a")], {"a": ART}) == {"MARLOW"}


def test_fact_check_needs_a_verdict_and_a_real_quote():
    def rejects(**k):
        reply = {"answer": "MARLOW", "quote": "Dana Marlow saved a penalty", "problem": "", "correct": True, **k}
        class Fake:
            def json(self, *a, **k): return Checks(checks=[reply])
        return Creator(Fake(), Playbook())._check([idea("MARLOW", art="a")], {"a": ART})
    assert rejects() == set()
    assert rejects(correct=False) == rejects(quote="Marlow scored the winning goal") == rejects(answer="OTHER") == {"MARLOW"}


def test_changes_outside_the_rules_are_rejected():
    ideas = {f"{i}A": idea(f"WORD{'ABCDEFGH'[i]}") for i in range(8)}
    c = Creator(FakeReflector(change(text="Use WORDA more often")), Playbook())
    assert "rejected_change" in c.improve(ideas, plays(4), 1) and not c.book.lessons
    c.llm = FakeReflector(change(action="remove_lesson", lesson_index=3))
    assert "rejected_change" in c.improve(ideas, plays(4), 2)
    c.llm = FakeReflector(change(action="set_oblique_share", oblique_share=0.0))
    c.improve(ideas, plays(4), 3)
    assert c.book.oblique_share == 0.25  # moves are capped


def test_fit_finds_the_best_weights_even_with_lopsided_data():
    rng = random.Random(1)
    for share in (0.5, 0.9, 1.0):
        obs = [Observation(x=[1.0] + [float(rng.random() < share) for _ in FEATURES[1:]], solved=rng.random() < 0.7, round=1) for _ in range(24)]
        learner = Learner(observations=obs)
        learner._fit()
        for j in range(len(FEATURES)):  # the slope is zero in every direction at the best point
            slope = sum((o.solved - sigmoid(sum(a * b for a, b in zip(learner.weights, o.x)))) * o.x[j] for o in obs)
            assert abs(slope - PRIOR_PRECISION * learner.weights[j]) < 0.01


def simulate(learning: bool, seed: int, rounds=5, finals=3) -> float:
    """A made-up player that knows headlines and its own topic, but not other articles."""
    rng, learner, late = random.Random(seed), Learner(), []
    topics = ["sports", "entertainment", "current_affairs", "other"]
    for r in range(rounds + finals):
        pool = [idea(f"W{chr(65 + i // 26)}{chr(65 + i % 26)}", rng.choice(topics), rng.choice(["headline", "body"]),
                     rng.choice(["direct", "oblique"]), rng.random() < 0.4) for i in range(36)]
        table = solve_table(pool, learner)
        best = max((rng.sample(pool, 8) for _ in range(1500)), key=lambda s: set_score(s, table))
        ideas, results = {f"{i}A": x for i, x in enumerate(best)}, []
        for p in PERSONAS:
            chance = lambda x: (0.9 if x.depth == "headline" else 0.8 if x.topic == HOME_TOPIC[p] else 0.15) - 0.15 * (x.style == "oblique")
            play, streak = Play(persona=p), 0
            for w in sorted(ideas, key=lambda w: -chance(ideas[w])):
                ok = rng.random() < chance(ideas[w])
                play.attempts.append(Attempt(word=w, guess=ideas[w].answer if ok else ""))
                play.words_solved += ok
                streak = 0 if ok else streak + 1
                if streak == MISS_LIMIT[p]:
                    play.gave_up = True
                    break
            results.append(play)
        if learning and r < rounds:
            learner.learn(ideas, results, r)
        if r >= rounds:
            late += [band_distance(x.words_solved) for x in results]
    return sum(late) / len(late)


def test_learning_beats_not_learning_on_a_simulated_player():
    seeds = range(12)
    on, off = (sum(simulate(flag, s) for s in seeds) / len(seeds) for flag in (True, False))
    print(f"\nsimulated distance from target: learning {on:.2f}, no learning {off:.2f}")
    assert on < off
