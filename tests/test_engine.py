"""Whole pipeline with stand-in models: 5 rounds, finals, comparison, stop and resume."""
import json
import re
from datetime import date

import pytest

import check_puzzle
from crossword import engine
from crossword.creator import Change, Checks, ClueEdits, Playbook, RawIdeas
from crossword.models import Article
from crossword.player import Player

NAMES = ("ROVERS MARLOW TRAILER BUDGET SENATE ALBUM SINGER TENNIS ORBIT RESCUE MERGER ACTOR MEDAL WICKET OSCAR TREATY "
         "ELECTION STRIKER DRAMA SONATA REPORT TARIFF LEADER COMET ISLAND TOTTEN NORWAY ARENA").split()
TOPICS = ["sports", "entertainment", "current_affairs", "other"]
CLUE = "Something readers noticed that morning"


def fake_day(day):
    return [Article(id=f"{day}-{i}", title=f"{n.title()} makes news" if i % 2 else "A busy day", url=f"https://x.test/{day}/{i}",
                    published_date=day, topic=TOPICS[i % 4], body=f"People spoke about {n.title()} today.") for i, n in enumerate(NAMES)]


class FakeCreatorLLM:
    def json(self, system, user, schema, temperature, **k):
        if schema is RawIdeas:
            found = re.findall(r"\[(\d+)\] .*\nPeople spoke about (\w+) today", user)
            return RawIdeas(ideas=[{"article": int(i), "answer": n, "clue": CLUE, "style": "direct"} for i, n in found])
        if schema is Checks:
            return Checks(checks=[{"answer": a, "quote": f"People spoke about {a.title()} today", "problem": "", "correct": True}
                                  for a in re.findall(r"ANSWER (\w+)", user)])
        if schema is ClueEdits:
            return ClueEdits(edits=[{"answer": a, "supported": True, "clue": CLUE} for a in re.findall(r"ANSWER (\w+)", user)])
        return Change(action="no_change", evidence="none", prediction="none")


class FakePlayerLLM:
    """Always answers blank on the first clue. Can be told to fail once, like a spent quota."""
    def __init__(self, fail_after=None): self.calls, self.fail_after = 0, fail_after
    def json(self, system, user, schema, temperature, **k):
        self.calls += 1
        if self.fail_after and self.calls > self.fail_after:
            raise RuntimeError("quota")
        return schema(word=re.findall(r"^(\d+[AD]) \(", user, re.M)[0], guess="", why="")


SUBMIT = date(2026, 12, 31)
QUIET = {"say": lambda *_: None}


@pytest.fixture(autouse=True)
def offline_news(monkeypatch):
    monkeypatch.setattr(engine, "fetch_day", fake_day)


def test_training_stops_and_resumes(tmp_path):
    llm, days = FakeCreatorLLM(), engine.training_days(SUBMIT)
    assert days == [f"2026-12-{d}" for d in range(23, 28)]
    with pytest.raises(RuntimeError):
        engine.train(tmp_path, days, llm, Player(FakePlayerLLM(fail_after=30)), **QUIET)
    assert sorted(p.name for p in (tmp_path / "rounds").glob("*.json")) == ["round-1.json", "round-2.json"]
    first = (tmp_path / "rounds/round-1.json").read_text()
    book = engine.train(tmp_path, days, llm, Player(FakePlayerLLM()), **QUIET)
    assert book.version == 5 and (tmp_path / "rounds/round-1.json").read_text() == first
    assert (tmp_path / "improvement_log.md").read_text().count("## Round") == 5


def test_finals_and_comparison_files_pass_the_checker(tmp_path):
    llm, days, final = FakeCreatorLLM(), engine.training_days(SUBMIT), engine.final_days(SUBMIT)
    assert final == ["2026-12-28", "2026-12-29", "2026-12-30"]
    engine.write_json(tmp_path / "training.json", {"days": days})
    with pytest.raises(SystemExit):
        engine.finals(tmp_path, final, llm, None, True, **QUIET)  # training not finished
    for v in ("v0", "v5"):
        engine.write_json(tmp_path / "playbooks" / f"{v}.json", Playbook().model_dump())
    for trained in (True, False):
        engine.finals(tmp_path, final, llm, Player(FakePlayerLLM()), trained, **QUIET)
    files = [*(tmp_path / "final").glob("*.json"), *(tmp_path / "untrained").glob("*.json")]
    assert len(files) == 6 and all(check_puzzle.check(json.loads(f.read_text())) == [] for f in files)
    assert engine.compare(tmp_path, **QUIET)["final"]["in_target"] == "0/9"
    with pytest.raises(SystemExit):
        engine.finals(tmp_path, days[:3], llm, None, True, **QUIET)  # not unseen days


def test_warm_up_learns_from_saved_rounds_and_leaves_v0_untrained(tmp_path):
    llm, old, new = FakeCreatorLLM(), tmp_path / "old", tmp_path / "new"
    engine.train(old, engine.training_days(SUBMIT), llm, Player(FakePlayerLLM()), **QUIET)
    days = ["2026-12-10", "2026-12-11"]
    with pytest.raises(RuntimeError):
        engine.train(new, days, llm, Player(FakePlayerLLM(fail_after=1)), warm_runs=[old], **QUIET)
    book = engine.train(new, days, llm, Player(FakePlayerLLM()), warm_runs=[old], **QUIET)  # resuming must not warm up twice
    assert len(book.learner.observations) == (5 + 2) * 24
    untrained = engine.read_json(new / "playbooks/v0.json")["learner"]
    assert not any(untrained["weights"]) and not untrained["observations"]
    assert "## Warm-up" in (new / "improvement_log.md").read_text()
    with pytest.raises(SystemExit):
        engine.finals(new, ["2026-12-23"], llm, None, True, **QUIET)  # a warm-up day is not unseen
