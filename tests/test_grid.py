import json
import math
import random
from itertools import combinations
from pathlib import Path

import pytest

import check_puzzle
from crossword import grid
from crossword.grid import build, search, too_similar
from crossword.models import HOME_TOPIC, MISS_LIMIT, WORDS

BY_TOPIC = {
    "sports": "WICKET MEDAL CRICKET FINAL COACH STRIKER GOAL PENALTY TROPHY LEAGUE STADIUM KOHLI TENNIS DERBY",
    "entertainment": "TRAILER ALBUM ACTOR SINGER OSCAR NETFLIX CONCERT DIRECTOR SEQUEL COMEDY FESTIVAL DRAMA",
    "current_affairs": "BUDGET MERGER ELECTION SENATE TARIFF TREATY MINISTER INFLATION COURT CEASEFIRE PROTEST",
    "other": "VACCINE CLIMATE ROCKET SATELLITE STORM ROBOT GLACIER FLOOD",
}
TOPIC = {w: t for t, ws in BY_TOPIC.items() for w in ws.split()}
POOL = sorted(TOPIC)


@pytest.fixture(autouse=True)
def small_budget(monkeypatch):
    """Fewer steps keep the suite quick; the real budget only improves scores."""
    monkeypatch.setattr(grid, "RESTARTS", 2)
    monkeypatch.setattr(grid, "STEPS", 1500)


def flat(words):
    return 0.0


def as_puzzle(layout):
    """A puzzle that is valid apart from whatever the layout gets wrong."""
    words = [dict(id=p.id, direction=p.direction, row=p.row, col=p.col, answer=p.answer, clue="?", topic="other",
                  source=dict(title="t", url="https://example.com", published_date="2026-12-30"))
             for p in layout.placements]
    plays = [dict(persona=who, gave_up=True, words_solved=0,
                  attempts=[dict(word=words[i]["id"], guess="") for i in range(MISS_LIMIT[who])])
             for who in HOME_TOPIC]
    return dict(puzzle_id="t", news_date="2026-12-30", grid=layout.grid, words=words, plays=plays)


def assert_valid(layout, pool=None):
    assert layout is not None
    assert check_puzzle.check(as_puzzle(layout)) == []
    answers = [p.answer for p in layout.placements]
    assert len(set(answers)) == WORDS
    assert not any(too_similar(a, b) for a, b in combinations(answers, 2))
    if pool:
        assert set(answers) <= set(pool)


def slots_on(*placed):
    """Slots from (word, 'A' or 'D', 0-based row, 0-based col)."""
    return [next(s for s in grid._slots(w) if (s.down, s.row, s.col) == (d == "D", r, c)) for w, d, r, c in placed]


@pytest.mark.parametrize("seed", range(25))
@pytest.mark.parametrize("size", [20, 25, 35, 45])
def test_news_lists_give_valid_grids(size, seed):
    pool = random.Random(f"{size}/{seed}").sample(POOL, size)
    assert_valid(build(pool, flat, seed=seed), pool)


def test_numbering_matches_the_sample_puzzle():
    sample = json.loads((Path(__file__).parent.parent / "sample_puzzle.json").read_text())
    slots = slots_on(*((w["answer"], w["id"][-1], w["row"] - 1, w["col"] - 1) for w in sample["words"]))
    layout = grid._layout(slots)
    assert layout.grid == sample["grid"]
    keys = ("answer", "direction", "row", "col", "id")
    assert [p.model_dump() for p in layout.placements] == [{k: w[k] for k in keys} for w in sample["words"]]


def test_fits_offers_exactly_the_legal_slots():
    """Compare the bitmask rules with a plain reading of the grid, on many partial grids."""
    words = ["STORM", "ROBOT", "MEDAL", "TREATY", "GOAL", "ACTOR", "OSCAR", "FLOOD", "DERBY", "COURT"]
    s = grid._Search(words, flat, 1e9, 1)
    blocked_by_adjacency = 0
    for _ in range(40):
        placed = s.refill([s.rng.choice(s.all_slots)], []).slots[:s.rng.randint(1, 5)]
        offered = {id(slot) for slot, _ in s.fits(placed, [])}
        for slot in s.all_slots:
            if slot.word in {p.word for p in placed}:
                continue
            letters = {}
            clash = False
            for p in [*placed, slot]:
                for bit, letter in p.letters.items():
                    clash |= letters.setdefault(bit, letter) != letter
            legal = not clash and grid_is_clean([*placed, slot], letters)
            assert (id(slot) in offered) == legal
            blocked_by_adjacency += not clash and not legal and any(slot.mask & p.mask for p in placed)
    assert blocked_by_adjacency > 0  # the rule was really exercised


def grid_is_clean(slots, letters):
    """Connected, and the runs of 2+ letters are exactly the slots."""
    at = {((b.bit_length() - 1) // 9, (b.bit_length() - 1) % 9): x for b, x in letters.items()}
    runs = set()
    for r, c in at:
        for down, dr, dc in ((False, 0, 1), (True, 1, 0)):
            if (r - dr, c - dc) not in at and (r + dr, c + dc) in at:
                word, y, x = "", r, c
                while (y, x) in at:
                    word += at[y, x]
                    y, x = y + dr, x + dc
                runs.add((word, down, r, c))
    if runs != {(s.word, s.down, s.row, s.col) for s in slots}:
        return False
    seen, todo = set(), [next(iter(at))]
    while todo:
        r, c = todo.pop()
        if (r, c) in at and (r, c) not in seen:
            seen.add((r, c))
            todo += [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]
    return len(seen) == len(at)


def test_side_by_side_words_are_unsound():
    # STORM and ROBOT both cross TREATY, but on neighbouring rows they spell stray down runs.
    assert not grid._sound(slots_on(("TREATY", "D", 0, 1), ("STORM", "A", 0, 0), ("ROBOT", "A", 1, 1)))
    assert grid._sound(slots_on(("TREATY", "D", 0, 1), ("STORM", "A", 0, 0)))


def test_same_seed_same_grid_whatever_the_input_order():
    score = lambda words: sum(len(w) for w in words)
    first = build(POOL, score, seed=7)
    assert build(POOL[::-1] + POOL[:5], score, seed=7) == first
    assert any(build(POOL, score, seed=s) != first for s in range(8, 11))


def test_topic_quota_is_met():
    def shortfall(words):
        # Graded, not pass/fail: a flat 0/1 score gives the search nothing to climb.
        topics = [TOPIC[w] for w in words]
        return -sum(abs(topics.count(t) - n) for t, n in
                    {"sports": 4, "entertainment": 1, "current_affairs": 3}.items())

    def met(layout):
        return shortfall([p.answer for p in layout.placements]) == 0

    seeds = range(8)
    assert sum(met(build(POOL, flat, seed=s)) for s in seeds) <= 2  # rare by luck
    for s in seeds:
        layout = build(POOL, shortfall, seed=s)
        assert_valid(layout)
        assert met(layout)


def test_score_outranks_crossings_and_stats_are_true():
    wanted = {"MEDAL", "ALBUM", "SENATE", "STORM", "ACTOR"}
    score = lambda words: len(wanted.intersection(words))
    layout, stats = search(POOL, score, seed=1)
    assert_valid(layout)
    assert stats.score == score([p.answer for p in layout.placements]) == len(wanted)
    shared = sum(len(p.answer) for p in layout.placements) - sum(ch != "#" for row in layout.grid for ch in row)
    assert stats.crossings == shared >= WORDS - 1
    assert not stats.timed_out


def test_each_set_is_scored_once_in_sorted_order():
    seen = []

    def score(words):
        seen.append(words)
        return 0.0

    build(POOL, score, seed=2)
    assert len(seen) == len(set(seen))
    assert all(isinstance(w, tuple) and list(w) == sorted(w) and len(w) == WORDS for w in seen)


def test_minus_infinity_and_nan_forbid_a_set():
    layout = build(POOL, lambda words: -math.inf if "MEDAL" in words else words.count("ALBUM"), seed=3)
    assert "MEDAL" not in [p.answer for p in layout.placements]
    assert build(POOL, lambda words: -math.inf, seed=3) is None
    assert build(POOL, lambda words: math.nan, seed=3) is None


def test_infeasible_lists_return_none():
    assert build([], flat) is None
    assert build(["STORM", "ROBOT", "MEDAL", "ACTOR", "OSCAR", "FLOOD", "GOAL"], flat) is None  # only 7
    assert build([a * 3 for a in "ABCDEFGHIJ"], flat) is None  # nothing can cross
    assert build(["GOAL", "GOALS", "ACTOR", "ACTORS", "STORM", "STORMS", "MEDAL", "MEDALS"], flat) is None


def test_unusable_answers_are_ignored():
    pool = POOL[:25] + ["AI", "PARLIAMENT", "lower", "A-LIST", "", "GOAL\n"]
    assert_valid(build(pool, lambda words: -len(set(words) - set(POOL)), seed=1), POOL)


def test_similar_answers():
    assert too_similar("GOAL", "GOALS") and too_similar("PARTIES", "PARTY") and too_similar("ART", "PARTY")
    assert not too_similar("ACTOR", "TRACTION")


def test_time_cap_stops_the_search(monkeypatch):
    monkeypatch.setattr(grid, "STEPS", 10**9)
    layout, stats = search(POOL, flat, seconds=0.5, seed=1)
    assert stats.timed_out
    assert_valid(layout)
