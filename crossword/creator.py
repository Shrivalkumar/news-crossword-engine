"""The creator agent: news in, crossword out, and one self-edit after each round."""
from __future__ import annotations

import re
import zlib
from typing import Literal

from pydantic import BaseModel, Field

from .grid import build
from .learner import FEATURES, Idea, Learner, band_distance, set_score, solve_table, solved_words
from .models import PERSONAS, WORDS, Article, Layout, Play

MAX_LESSONS = 6
REVERT_MARGIN = 0.67  # two words in total across personas; smaller drops are mostly luck
COMMON = set("the and for her his him its one two who was are has had not but all any can out new old off own per via yet".split())
PROMPT_WORDS = 130  # keeps each topic call inside Groq's free tokens-per-minute limit


class Proof(BaseModel):
    persona: Literal["sports_fan", "entertainment_fan", "current_affairs_fan"]
    word: str = Field(description='word id such as "3A"')
    result: Literal["solved", "missed"] = Field(description="missed covers wrong, blank and not reached")


class Change(BaseModel):
    """One small self-edit, tested on the next round."""
    action: Literal["add_lesson", "replace_lesson", "remove_lesson", "set_oblique_share", "no_change"]
    lesson_index: int = Field(default=-1, description="0-based; for replace_lesson and remove_lesson, else -1")
    text: str = Field(default="", description="the lesson, for add_lesson and replace_lesson, else empty")
    oblique_share: float = Field(default=-1, description="0 to 1, for set_oblique_share, else -1")
    evidence: str = Field(description="what in the plays supports this, in one or two sentences")
    proof: list[Proof] = Field(default_factory=list, description="the 1 to 6 results the evidence rests on; code checks each one")
    prediction: str = Field(description="what should be different in the next round")


class Settings(BaseModel):
    lessons: list[str]
    oblique_share: float


class Playbook(BaseModel):
    """Everything about the creator that can change. Saved after every round."""
    version: int = 0
    lessons: list[str] = Field(default_factory=list)
    oblique_share: float = 0.5
    learner: Learner = Field(default_factory=Learner)
    # The settings to go back to while a change is on trial, and the score it must not clearly worsen.
    trial_from: Settings | None = None
    baseline: float | None = None


class RawIdea(BaseModel):
    article: int
    answer: str
    clue: str
    style: Literal["direct", "oblique"]


class RawIdeas(BaseModel):
    ideas: list[RawIdea]


class ClueEdit(BaseModel):
    answer: str
    supported: bool = Field(description="false if the article does not back up the clue and answer")
    clue: str


class ClueEdits(BaseModel):
    edits: list[ClueEdit]


class Check(BaseModel):
    answer: str
    quote: str = Field(description="4 to 20 words copied exactly from TEXT that best back up the clue")
    problem: str = Field(description="the mismatch between clue, answer and TEXT, or empty if there is none")
    correct: bool


class Checks(BaseModel):
    checks: list[Check]


WRITER = """You set a small daily news crossword for general readers. From the articles, suggest answers with clues.
Rules:
- An answer is ONE word of 3 to 9 letters copied exactly from its article: a surname, place, team, title word or strong noun. No abbreviations, plurals of dull words, or filler.
- Do not give only names: about a third should be everyday words (such as a job, object, place type or event) that matter in the story.
- Mix answers found in headlines with answers found only in the article text.
- The clue is a fresh, lively phrase of 4 to 14 words, true according to the article, with one clear answer.
- Never put the answer, or a form of it, in the clue. Never write "the article" or "according to".
- Never reuse a run of four or more words from the headline; say it a new way.
- style "direct" plainly describes the answer using the news. style "oblique" is a wittier or less obvious angle that is still fair.
- Skip stories about sexual violence, abuse, killings, war casualties or disasters completely. This is a pleasant daily puzzle."""

EDITOR = """You are the final editor of a news crossword. For each entry, compare the clue with its article text.
Set supported=false if the clue or answer is not backed by the text. Otherwise return the clue, improved only if it is
unclear, dull, clumsy or has several equally good answers. Keep its difficulty and angle. 4 to 14 words. Never include the answer
or a form of it."""

CHECKER = """You are a strict fact-checker for a news crossword. Trust only TEXT. Check every detail of each CLUE against it:
- Kind: is the answer really the kind of thing the clue says? A club is not a city, a surname is not a team.
- Number: a plural answer needs a clue for several things, a singular answer a clue for one.
- Dates, ages, times and amounts: compare each with TEXT, counting from the PUBLISHED date. "Will turn 100" is not "turned 100".
- Who did what: the right person, place and action.
Set correct=false for any false or unsupported detail. Wit, paraphrase and leaving things out are fine. Check every answer."""

REFLECTOR = """You are the self-improvement step of a crossword creator. Three personas just played your puzzle.
Goal: every persona solves 5 or 6 of 8 words. Fewer is too hard, more is too easy.
A separate statistical model already learns which TYPES of word to select. Your job is what it cannot do: how to write clues and pick
answers. Study wrong and blank guesses: was the clue vague, the answer obscure, or did it
fit another word? If someone solved 7 or 8, ask what gave answers away. Then make exactly ONE small change to your playbook, or no_change if everyone is on target
or there is no clear evidence. Every result you cite in proof is checked against the plays; a false one voids your change.
A lesson must be a general instruction for future days: never mention today's answers, people or stories. Under 30 words."""


def letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


def leaks(answer: str, clue: str) -> bool:
    a = answer.lower()
    if a in letters(clue):
        return True
    stem = a[:max(4, len(a) - 3)]
    for w in re.findall(r"[a-z]+", clue.lower()):
        root = re.sub(r"(ing|ed|er|s)$", "", w)
        if (len(a) >= 5 and w.startswith(stem)) or (len(root) >= 3 and w not in COMMON and a.startswith(root)):
            return True
    return False


def clue_ok(answer: str, clue: str) -> bool:
    return 3 <= len(clue.split()) <= 16 and not leaks(answer, clue) and "article" not in clue.lower()


def copies_title(clue: str, title: str) -> bool:
    """Four words in a row from the headline would turn solving into looking up text."""
    c, t = (re.findall(r"[a-z0-9]+", x.lower()) for x in (clue, title))
    runs = {tuple(t[i:i + 4]) for i in range(len(t) - 3)}
    return any(tuple(c[i:i + 4]) in runs for i in range(len(c) - 3))


def false_proof(change: Change, ideas: dict[str, Idea], plays: list[Play]) -> str | None:
    """Models sometimes cite plays that never happened. Such a change is not learning, so refuse it."""
    if change.action == "no_change":
        return None
    if not change.proof:
        return "no results were cited as proof"
    solved = {p.persona: solved_words(p, ideas) for p in plays}
    for x in change.proof:
        if x.word not in ideas or (x.word in solved[x.persona]) != (x.result == "solved"):
            return f"false evidence: {x.persona} {x.word} was not {x.result}"
    return None


def shown_text(article: Article) -> str:
    return " ".join(article.body.split()[:PROMPT_WORDS])


def source_text(article: Article) -> str:
    return f"{article.title}. {shown_text(article)}"


def quoted(quote: str, text: str) -> bool:
    return len(letters(quote)) >= 10 and all(letters(part) in letters(text) for part in re.split(r"\.\.\.|…", quote))


def to_idea(raw: RawIdea, articles: list[Article], titles: str = "") -> Idea | None:
    """Turn a model suggestion into an idea, or reject it. The model is never trusted on facts code can check."""
    if not 0 <= raw.article < len(articles):
        return None
    art, answer = articles[raw.article], raw.answer.strip().upper()
    if not re.fullmatch(r"[A-Z]{3,9}", answer) or not clue_ok(answer, raw.clue) or copies_title(raw.clue, art.title):
        return None
    word = re.compile(rf"\b{answer}\b", re.I)
    in_title, body = bool(word.search(art.title)), shown_text(art)
    if not in_title and not word.search(body):
        return None
    return Idea(
        answer=answer, clue=raw.clue.strip(), article_id=art.id, topic=art.topic, style=raw.style,
        depth="headline" if in_title or word.search(titles) else "body",  # any headline: every persona sees them all
        everyday=bool(re.search(rf"\b{answer.lower()}\b", body)),
    )


class Creator:
    def __init__(self, llm, playbook: Playbook):
        self.llm, self.book = llm, playbook

    # ---- making a puzzle -------------------------------------------------
    def suggest(self, articles: list[Article], salt: str = "") -> dict[str, Idea]:
        lessons = "\n".join(f"- {x}" for x in self.book.lessons) or "- none yet"
        titles = "\n".join(a.title for a in articles)
        found: dict[str, Idea] = {}
        for topic in ("sports", "entertainment", "current_affairs", "other"):
            group = [a for a in articles if a.topic == topic]
            if not group:
                continue
            text = "\n\n".join(f"[{i}] {a.title}\n{shown_text(a)}" for i, a in enumerate(group))
            want = min(12, 2 * len(group))
            user = (f"Lessons from earlier rounds:\n{lessons}\n\nAbout {self.book.oblique_share:.0%} of clues should be oblique.\n"
                    f"Give {want} ideas, about half with answers from headlines, using as many different articles as you can.\n\n{text}")
            for raw in self.llm.json(WRITER, user, RawIdeas, 0.6, cache_salt=salt).ideas:
                idea = to_idea(raw, group, titles)
                if idea:
                    found.setdefault(idea.answer, idea)
        return found

    def create(self, articles: list[Article]) -> tuple[Layout, dict[str, Idea]]:
        """Return a layout and its ideas keyed by crossword id."""
        by_id = {a.id: a for a in articles}
        seed = zlib.crc32(articles[0].published_date.encode())
        pool, approved, banned = {}, set(), set()
        for batch in range(3):  # a second or third batch only if the first cannot fill a grid
            fresh = {a: i for a, i in self.suggest(articles, f"batch-{batch}" if batch else "").items()
                     if a not in banned and a not in pool}
            pool |= fresh
            while len(pool) >= WORDS:
                table = solve_table(list(pool.values()), self.book.learner)
                layout = build(sorted(pool), lambda s: set_score([pool[a] for a in s], table), 20.0, seed)
                if layout is None:
                    break
                chosen = [pool[p.answer] for p in layout.placements]
                new = [i for i in chosen if i.answer not in approved]
                rejected = self._edit(new, by_id)
                rejected |= self._check([i for i in new if i.answer not in rejected], by_id)
                approved |= {i.answer for i in chosen} - rejected
                if not rejected:
                    return layout, {p.id: pool[p.answer] for p in layout.placements}
                banned |= rejected
                for answer in rejected:
                    del pool[answer]
        raise RuntimeError(f"No valid puzzle for {articles[0].published_date} from {len(pool)} ideas")

    def _edit(self, chosen: list[Idea], by_id: dict[str, Article]) -> set[str]:
        """Polish clues in place. Returns answers to drop, including any the editor skipped."""
        if not chosen:
            return set()
        text = "\n\n".join(f"ANSWER {i.answer}\nCLUE {i.clue}\nSTYLE {i.style}\nTEXT {source_text(by_id[i.article_id])}"
                           for i in chosen)
        edits = {e.answer.strip().upper(): e for e in self.llm.json(EDITOR, text, ClueEdits, 0.3).edits}
        rejected = set()
        for idea in chosen:
            edit = edits.get(idea.answer)
            if edit is None or not edit.supported:
                rejected.add(idea.answer)
            elif clue_ok(idea.answer, edit.clue) and not copies_title(edit.clue, by_id[idea.article_id].title):
                idea.clue = edit.clue.strip()
        return rejected

    def _check(self, chosen: list[Idea], by_id: dict[str, Article]) -> set[str]:
        """Fact-check the final wording, after editing. Returns answers to drop; no verdict or a made-up quote also fails."""
        if not chosen:
            return set()
        text = "\n\n".join(f"ANSWER {i.answer}\nCLUE {i.clue}\nPUBLISHED {by_id[i.article_id].published_date}\nTEXT {source_text(by_id[i.article_id])}"
                           for i in chosen)
        checks = {c.answer.strip().upper(): c for c in self.llm.json(CHECKER, text, Checks, 0.0).checks}
        return {i.answer for i in chosen
                if (c := checks.get(i.answer)) is None or not c.correct or not quoted(c.quote, source_text(by_id[i.article_id]))}

    # ---- improving -------------------------------------------------------
    def improve(self, ideas: dict[str, Idea], plays: list[Play], round_no: int) -> dict:
        """Learn from one round. Input is the puzzle and the plays, nothing else about the player."""
        book = self.book
        distance = round(sum(band_distance(p.words_solved) for p in plays) / len(plays), 2)
        entry = {
            "expected_solves": book.learner.expected(list(ideas.values())),
            "forecast_error": book.learner.brier(ideas, plays),
            "distance_from_target": distance,
        }
        report = self._report(ideas, plays)  # taken before any revert, so it shows the lessons these clues were written with
        entry["last_change"] = self._keep_or_revert(distance)
        old = list(book.learner.weights)
        book.learner.learn(ideas, plays, round_no)
        entry["weight_changes"] = {f: [a, b] for f, a, b in zip(FEATURES, old, book.learner.weights) if abs(a - b) >= 0.05}

        report += "\n\nLast change: " + entry["last_change"] + "\nLessons after that decision (edit these):\n"
        report += "\n".join(f"[{i}] {x}" for i, x in enumerate(book.lessons)) or "none"
        change = self.llm.json(REFLECTOR, report, Change, 0.3)
        before = Settings(lessons=list(book.lessons), oblique_share=book.oblique_share)
        problem = false_proof(change, ideas, plays) or self._apply(change, ideas)
        if problem:
            entry["rejected_change"] = problem
        book.trial_from = None if problem or change.action == "no_change" else before
        entry["change"] = change.model_dump()
        book.version += 1
        entry["playbook_version"], entry["lessons"], entry["oblique_share"] = book.version, list(book.lessons), book.oblique_share
        return entry

    def _keep_or_revert(self, distance: float) -> str:
        """Undo the last change if the round was clearly worse. One round is weak evidence, hence the margin."""
        book = self.book
        if book.trial_from is None:
            book.baseline = distance
            return "nothing on trial"
        moved = f"distance {book.baseline} -> {distance}"
        if distance < book.baseline + REVERT_MARGIN:
            book.baseline = distance
            return f"kept ({moved})"
        book.lessons, book.oblique_share = list(book.trial_from.lessons), book.trial_from.oblique_share
        return f"reverted ({moved})"  # the baseline stays: it belongs to the settings we went back to

    def _apply(self, change: Change, ideas: dict[str, Idea]) -> str | None:
        """Apply a change if it is within bounds. Returns the reason when it is not."""
        book, text = self.book, change.text.strip()
        if change.action in ("add_lesson", "replace_lesson"):
            if not text or len(text.split()) > 40:
                return "lesson is empty or too long"
            names = {i.answer.lower() for i in ideas.values() if not i.everyday}
            if names & set(re.findall(r"[a-z]+", text.lower())):
                return "lesson names one of today's answers, so it is not general"
        if change.action in ("replace_lesson", "remove_lesson") and not 0 <= change.lesson_index < len(book.lessons):
            return "lesson_index does not exist"
        if change.action == "add_lesson":
            if len(book.lessons) >= MAX_LESSONS:
                return "playbook is full; a lesson must be replaced instead"
            book.lessons.append(text)
        elif change.action == "replace_lesson":
            book.lessons[change.lesson_index] = text
        elif change.action == "remove_lesson":
            book.lessons.pop(change.lesson_index)
        elif change.action == "set_oblique_share":
            if not 0 <= change.oblique_share <= 1:
                return "oblique_share must be between 0 and 1"
            step = max(-0.25, min(0.25, change.oblique_share - book.oblique_share))
            book.oblique_share = round(book.oblique_share + step, 2)
        return None

    def _report(self, ideas: dict[str, Idea], plays: list[Play]) -> str:
        lines = ["Lessons in force for this puzzle:"] + [f"[{i}] {x}" for i, x in enumerate(self.book.lessons)]
        lines += [f"Oblique share for this puzzle: {self.book.oblique_share}", "", "Results:"]
        for play in plays:
            lines.append(f"{play.persona}: solved {play.words_solved} of 8{', gave up' if play.gave_up else ''}")
        by_persona = {p.persona: ({a.word: a for a in p.attempts}, solved_words(p, ideas)) for p in plays}
        for word_id, idea in ideas.items():
            lines.append(f"\n{word_id} {idea.answer} | {idea.topic} | answer in {idea.depth} | {idea.style} | clue: {idea.clue}")
            for persona in PERSONAS:
                tried, solved = by_persona[persona]
                a = tried.get(word_id)
                result = "not reached" if a is None else "solved" if word_id in solved else f"wrong: {a.guess}" if a.guess else "blank"
                lines.append(f"  {persona}: {result}" + (f" (saw {a.pattern})" if a else ""))
        return "\n".join(lines)
