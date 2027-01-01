"""Runs rounds, finals and the untrained comparison, and saves every step so a stopped run resumes."""
from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

import check_puzzle

from .creator import Creator, Playbook
from .learner import FEATURES, Idea, band_distance
from .models import PERSONAS, Article, Layout, Play
from .news import fetch_day
from .referee import PuzzleWord

ROUNDS, FINALS = 5, 3


def final_days(submit: date) -> list[str]:
    return [(submit - timedelta(days=n)).isoformat() for n in range(FINALS, 0, -1)]


def training_days(submit: date) -> list[str]:
    return [(submit - timedelta(days=n)).isoformat() for n in range(FINALS + ROUNDS, FINALS, -1)]


def write_json(path: Path, data) -> None:
    """Write then rename, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def puzzle_json(puzzle_id: str, day: str, layout: Layout, ideas: dict[str, Idea], articles: list[Article], plays: list[Play]) -> dict:
    by_id = {a.id: a for a in articles}
    words = []
    for p in layout.placements:
        idea, art = ideas[p.id], by_id[ideas[p.id].article_id]
        words.append({
            "id": p.id, "direction": p.direction, "row": p.row, "col": p.col, "answer": p.answer,
            "clue": idea.clue, "topic": idea.topic,
            "source": {"title": art.title, "url": art.url, "published_date": art.published_date},
        })
    return {
        "puzzle_id": puzzle_id, "news_date": day, "grid": layout.grid, "words": words,
        "plays": [{"persona": p.persona, "attempts": [{"word": a.word, "guess": a.guess} for a in p.attempts],
                   "gave_up": p.gave_up, "words_solved": p.words_solved} for p in plays],
    }


def make_and_play(creator: Creator, player, puzzle_id: str, day: str) -> tuple[dict, dict[str, Idea], list[Play]]:
    articles = fetch_day(day)
    layout, ideas = creator.create(articles)
    words = [PuzzleWord(id=p.id, direction=p.direction, row=p.row, col=p.col, answer=p.answer, clue=ideas[p.id].clue)
             for p in layout.placements]
    plays = [player.play(persona, words, articles) for persona in PERSONAS]
    puzzle = puzzle_json(puzzle_id, day, layout, ideas, articles, plays)
    errors = check_puzzle.check(puzzle)
    if errors:
        raise RuntimeError(f"{puzzle_id} failed check_puzzle.py: {errors}")
    return puzzle, ideas, plays


def scores(puzzle: dict) -> dict[str, int]:
    return {p["persona"]: p["words_solved"] for p in puzzle["plays"]}


def warm_up(book: Playbook, runs: list[Path]) -> list[dict]:
    """Learn difficulty from rounds already played in earlier runs. Free, and only the statistics carry over, not lessons."""
    used = []
    for path in (p for run in runs for p in sorted((run / "rounds").glob("round-*.json"))):
        r = read_json(path)
        ideas = {k: Idea.model_validate(i) for k, i in r["ideas"].items()}
        book.learner.learn(ideas, [Play.model_validate(p) for p in r["plays"]], 0)
        used.append({"file": path.as_posix(), "news_date": r["puzzle"]["news_date"], "words_solved": scores(r["puzzle"])})
    if runs and not used:
        raise SystemExit(f"No saved rounds found in {', '.join(map(str, runs))}")
    return used


def train(root: Path, days: list[str], creator_llm, player, say=print, warm_runs: list[Path] = ()) -> Playbook:
    meta = root / "training.json"
    if meta.exists() and read_json(meta)["days"] != days:
        days = read_json(meta)["days"]
        say(f"Resuming the training already saved for {days[0]} to {days[-1]}.")
    book = Playbook()
    write_json(root / "playbooks" / "v0.json", book.model_dump())  # the untrained creator, before any warm-up
    warm_file = root / "playbooks" / "warm-up.json"
    if meta.exists():
        used = read_json(meta).get("warm_up", [])
        if used:
            book = Playbook.model_validate(read_json(warm_file))
    else:
        used = warm_up(book, list(warm_runs))
        if used:
            write_json(warm_file, book.model_dump())
            say(f"Warm-up: learned from {len(used)} saved rounds")
    write_json(meta, {"days": days, "warm_up": used})
    for n, day in enumerate(days, 1):
        round_file, book_file = root / "rounds" / f"round-{n}.json", root / "playbooks" / f"v{n}.json"
        if round_file.exists() and book_file.exists():
            book = Playbook.model_validate(read_json(book_file))
            say(f"Round {n} ({day}): already done")
            continue
        creator = Creator(creator_llm, book)
        puzzle, ideas, plays = make_and_play(creator, player, f"round-{n}", day)
        entry = creator.improve(ideas, plays, n)
        write_json(book_file, book.model_dump())
        write_json(round_file, {"round": n, "puzzle": puzzle, "ideas": {k: i.model_dump() for k, i in ideas.items()},
                                "plays": [p.model_dump() for p in plays], "learning": entry})
        write_log(root)
        say(f"Round {n} ({day}): {scores(puzzle)} | {entry['change']['action']} | {getattr(creator_llm, 'tokens', 0)} creator tokens so far")
    write_log(root)
    return book


def finals(root: Path, days: list[str], creator_llm, player, trained: bool, say=print) -> None:
    """Play unseen days with a frozen playbook: the trained one, or v0 for the comparison."""
    if not (root / "training.json").exists():
        raise SystemExit("Training is not finished. Run: python3 -m crossword train")
    training = read_json(root / "training.json")
    train_days = training["days"]
    seen = set(train_days) | {w["news_date"] for w in training.get("warm_up", [])}
    if set(days) & seen:
        raise SystemExit(f"Final days {days} overlap days used in training {sorted(seen)}; choose other days.")
    version, folder = (f"v{len(train_days)}", "final") if trained else ("v0", "untrained")
    book_file = root / "playbooks" / f"{version}.json"
    if not book_file.exists():
        raise SystemExit("Training is not finished. Run: python3 -m crossword train")
    book_hash = hashlib.sha256(book_file.read_bytes()).hexdigest()[:12]
    for n, day in enumerate(days, 1):
        path, details = root / folder / f"final-{n}.json", root / f"{folder}-details" / f"final-{n}.json"
        if (path.exists() and details.exists() and read_json(path)["news_date"] == day
                and read_json(details)["playbook"] == book_hash):
            say(f"{folder} {day}: already done")
            continue
        creator = Creator(creator_llm, Playbook.model_validate(read_json(book_file)))
        puzzle, ideas, plays = make_and_play(creator, player, f"final-{n}", day)
        write_json(details, {"playbook": book_hash, "ideas": {k: i.model_dump() for k, i in ideas.items()}, "plays": [p.model_dump() for p in plays],
                    "expected_solves": creator.book.learner.expected(list(ideas.values())),
                    "forecast_error": creator.book.learner.brier(ideas, plays)})
        write_json(path, puzzle)
        say(f"{folder} {day}: {scores(puzzle)}")


def summarise(puzzles: list[dict]) -> dict:
    solved = [s for p in puzzles for s in scores(p).values()]
    return {"puzzles": len(puzzles), "in_target": f"{sum(band_distance(s) == 0 for s in solved)}/{len(solved)}",
            "mean_distance": round(sum(map(band_distance, solved)) / max(1, len(solved)), 2)}


def compare(root: Path, say=print) -> dict:
    result = {}
    for folder in ("untrained", "final"):
        puzzles = [read_json(p) for p in sorted((root / folder).glob("final-*.json"))]
        result[folder] = {**summarise(puzzles), "scores": {p["news_date"]: scores(p) for p in puzzles}}
        say(f"{folder}: {result[folder]}")
    if result["final"]["scores"].keys() != result["untrained"]["scores"].keys():
        say("Warning: the two sets cover different days, so this is not a fair comparison yet.")
    write_json(root / "comparison.json", result)
    return result


def write_log(root: Path) -> None:
    """The improvement log, generated only from saved rounds."""
    out = ["# Improvement log", "", "Written by `crossword/engine.py` from the saved rounds. Target: 5 or 6 of 8 for every persona.", ""]
    entries = []
    if used := read_json(root / "training.json").get("warm_up"):
        weights = read_json(root / "playbooks" / "warm-up.json")["learner"]["weights"]
        out += ["## Warm-up: rounds replayed from earlier runs", "",
                "Before round 1, the difficulty model learned from these saved plays. No lessons were carried over.", "",
                *(f"- {w['news_date']} (`{w['file']}`): " + ", ".join(f"{k} {v}/8" for k, v in w["words_solved"].items()) for w in used),
                "- Weights after warm-up: " + ", ".join(f"{f} {w:+.2f}" for f, w in zip(FEATURES, weights)), ""]
    for path in sorted((root / "rounds").glob("round-*.json")):
        r = read_json(path)
        s, e, c = scores(r["puzzle"]), r["learning"], r["learning"]["change"]
        entries.append({"round": r["round"], "news_date": r["puzzle"]["news_date"], "words_solved": s, **e})
        out += [f"## Round {r['round']}: news of {r['puzzle']['news_date']}", "",
                "- Solved: " + ", ".join(f"{k} {v}/8" for k, v in s.items()),
                "- Creator expected: " + ", ".join(f"{k} {v}" for k, v in e["expected_solves"].items()),
                f"- Average distance from target: {e['distance_from_target']}. Forecast error: {e['forecast_error']} (0.25 is a coin flip)",
                f"- Previous change: {e['last_change']}",
                f"- New change: {c['action']}" + (f": {c['text']}" if c["text"] else ""),
                f"- Evidence: {c['evidence']}", f"- Prediction: {c['prediction']}"]
        if "rejected_change" in e:
            out.append(f"- Change rejected by code: {e['rejected_change']}")
        out += ["- Learned weights that moved: " + (", ".join(f"{k} {a:+.2f} to {b:+.2f}" for k, (a, b) in e["weight_changes"].items()) or "none"),
                f"- Playbook now v{e['playbook_version']}: {len(e['lessons'])} lessons, oblique share {e['oblique_share']}", ""]
    (root / "improvement_log.md").write_text("\n".join(out), encoding="utf-8")
    write_json(root / "improvement_log.json", entries)
