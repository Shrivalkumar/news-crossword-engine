"""Places 8 answers in a 9x9 crossword grid.

Large neighbourhood search over valid layouts. Each step takes 1 to 3 words out of the current
grid and refills the gap with legal placements. The last word added is the one that gives the
best score out of every legal choice. A grid is ranked by (number of words, score, crossings), so
the same loop builds a first grid, then improves its score, then its crossings.

Picking the best 8 words first and then trying to fit them was tried and dropped: at typical news
word lengths most 8-word sets were never packed, so the search must stay inside sets that fit.

Moves are accepted by late acceptance: a new grid is kept if it is at least as good as the grid
HISTORY steps ago. That needs no temperature, so it works for any score scale.
"""
from __future__ import annotations

import math
import random
import re
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from crossword.models import SIZE, WORDS, Direction, Layout, Placement

Score = Callable[[tuple[str, ...]], float]

# The iteration budget. This, not the clock, normally ends a search.
RESTARTS = 4
STEPS = 2500  # per restart
HISTORY = 100
REMOVE = (1, 1, 2, 2, 3)  # how many words a step takes out, drawn at random

_CELLS = SIZE * SIZE
_ALL = (1 << _CELLS) - 1
_COL_FIRST = sum(1 << (r * SIZE) for r in range(SIZE))
_NOT_FIRST = _ALL & ~_COL_FIRST
_NOT_LAST = _ALL & ~(_COL_FIRST << (SIZE - 1))


@dataclass(frozen=True, slots=True, eq=False)
class _Slot:
    """One word at one position, as bitmasks over the 81 cells (bit = row * 9 + col)."""
    word: str
    down: bool
    row: int
    col: int
    mask: int
    ends: int  # the cells just before and after the word, which must stay black
    letters: dict[int, str]  # cell bit -> letter


@dataclass(slots=True)
class Stats:
    """What a search did. `timed_out` means the grid may differ on a slower or faster machine."""
    score: float = -math.inf
    crossings: int = 0
    steps: int = 0
    score_calls: int = 0  # distinct word sets scored
    timed_out: bool = False


@dataclass(slots=True)
class _State:
    slots: list[_Slot]
    rank: tuple[int, float, int]  # (words placed, score, crossings)


def too_similar(a: str, b: str) -> bool:
    """True if one answer contains the other or is a simple plural of it."""
    if len(a) > len(b):
        a, b = b, a
    return a in b or (a.endswith("Y") and b == a[:-1] + "IES")


def _slots(word: str) -> list[_Slot]:
    out = []
    for down in (False, True):
        step = SIZE if down else 1
        for line in range(SIZE):
            for start in range(SIZE - len(word) + 1):
                row, col = (start, line) if down else (line, start)
                first = row * SIZE + col
                bits = [1 << (first + i * step) for i in range(len(word))]
                ends = 0
                if start > 0:
                    ends |= bits[0] >> step
                if start + len(word) < SIZE:
                    ends |= bits[-1] << step
                out.append(_Slot(word, down, row, col, sum(bits), ends, dict(zip(bits, word))))
    return out


def _bits(mask: int) -> Iterable[int]:
    while mask:
        bit = mask & -mask
        yield bit
        mask ^= bit


def _masks(slots: Iterable[_Slot]) -> tuple[int, int]:
    across = down = 0
    for s in slots:
        if s.down:
            down |= s.mask
        else:
            across |= s.mask
    return across, down


def _sound(slots: Sequence[_Slot]) -> bool:
    """True if the words are connected and every run of 2+ letters is one of them."""
    across, down = _masks(slots)
    filled = across | down
    # Two neighbouring letters must belong to the same word, so to a word in that direction.
    if filled & (filled & _NOT_FIRST) >> 1 != across & (across & _NOT_FIRST) >> 1:
        return False
    if filled & filled >> SIZE != down & down >> SIZE:
        return False
    reached, rest = 0, list(slots)
    while rest:
        near = [s for s in rest if not reached or s.mask & reached]
        if not near:
            return False
        if not reached:
            near = near[:1]
        for s in near:
            reached |= s.mask
            rest.remove(s)
    return True


class _Search:
    def __init__(self, words: Sequence[str], score: Score, seconds: float, seed: int):
        self.words = words
        self.rng = random.Random(seed)
        self.deadline = time.perf_counter() + seconds
        self.stats = Stats()
        self._score = score
        self._memo: dict[tuple[str, ...], float] = {}
        self.clash = {a: {b for b in words if too_similar(a, b)} for a in words}  # includes itself
        self.all_slots = [s for w in words for s in _slots(w)]
        # (cell bit, letter, runs down?) -> every slot that puts that letter in that cell
        self.index: dict[tuple[int, str, bool], list[_Slot]] = {}
        for s in self.all_slots:
            for bit, letter in s.letters.items():
                self.index.setdefault((bit, letter, s.down), []).append(s)

    def value(self, words: Iterable[str]) -> float:
        key = tuple(sorted(words))
        if key not in self._memo:
            raw = float(self._score(key))
            # Rounding makes float noise count as a tie, so crossings can decide it.
            self._memo[key] = -math.inf if math.isnan(raw) else round(raw, 9)
            self.stats.score_calls += 1
        return self._memo[key]

    def fits(self, slots: list[_Slot], banned: list[_Slot]) -> list[tuple[_Slot, int]]:
        """Every slot that can legally join the grid, with the number of words it crosses."""
        across, down = _masks(slots)
        filled = across | down
        letters: dict[int, str] = {}
        used: set[str] = set()
        for s in slots:
            letters.update(s.letters)
            used |= self.clash[s.word]
        out = []
        for cell in _bits(filled):
            for runs_down, same in ((False, across), (True, down)):
                if cell & same:
                    continue
                for s in self.index.get((cell, letters[cell], runs_down), ()):
                    if s.ends & filled or s.mask & same or s.word in used:
                        continue
                    hit = s.mask & filled
                    if hit != cell:
                        if hit & -hit != cell:
                            continue  # already seen from its first crossing
                        if any(letters[b] != s.letters[b] for b in _bits(hit)):
                            continue
                    # New letters may not touch a neighbour sideways: that spells a stray run.
                    new = s.mask ^ hit
                    if runs_down:
                        beside = (new & _NOT_LAST) << 1 | (new & _NOT_FIRST) >> 1
                    else:
                        beside = new << SIZE | new >> SIZE
                    if not beside & filled and s not in banned:
                        out.append((s, hit.bit_count()))
        return out

    def refill(self, slots: list[_Slot], banned: list[_Slot]) -> _State:
        """Add words until there are 8 or nothing fits."""
        slots = list(slots)
        while len(slots) < WORDS:
            options = self.fits(slots, banned)
            if not options:
                break
            if len(slots) == WORDS - 1:
                words = [s.word for s in slots]
                slot = max(options, key=lambda o: (self.value([*words, o[0].word]), o[1], self.rng.random()))[0]
            else:
                slot = self.rng.choice(options)[0]
            slots.append(slot)
        # Each crossing is one cell shared by two words.
        across, down = _masks(slots)
        crossings = (across & down).bit_count()
        value = self.value(s.word for s in slots) if len(slots) == WORDS else -math.inf
        return _State(slots, (len(slots), value, crossings))

    def step(self, state: _State) -> _State | None:
        """A neighbour of state, or None if the words picked cannot be taken out."""
        count = min(self.rng.choice(REMOVE), len(state.slots) - 1)
        gone = self.rng.sample(state.slots, count)
        kept = [s for s in state.slots if s not in gone]
        return self.refill(kept, gone) if _sound(kept) else None

    def run(self) -> list[_Slot] | None:
        best: _State | None = None
        for _ in range(RESTARTS):
            now = self.refill([self.rng.choice(self.all_slots)], [])
            if best is None or now.rank > best.rank:
                best = now
            history = [now.rank] * HISTORY
            for i in range(STEPS):
                if time.perf_counter() > self.deadline:
                    self.stats.timed_out = True
                    break
                self.stats.steps += 1
                new = self.step(now)
                if new and (new.rank >= now.rank or new.rank >= history[i % HISTORY]):
                    now = new
                    if now.rank > best.rank:
                        best = now
                history[i % HISTORY] = now.rank
        words, self.stats.score, self.stats.crossings = best.rank
        return best.slots if words == WORDS and self.stats.score > -math.inf else None


def _layout(slots: list[_Slot]) -> Layout:
    cells = [["#"] * SIZE for _ in range(SIZE)]
    for s in slots:
        for bit, letter in s.letters.items():
            r, c = divmod(bit.bit_length() - 1, SIZE)
            cells[r][c] = letter
    numbers = {start: n for n, start in enumerate(sorted({(s.row, s.col) for s in slots}), 1)}
    placements = []
    for s in sorted(slots, key=lambda s: (s.row, s.col, s.down)):
        direction: Direction = "down" if s.down else "across"
        placements.append(Placement(answer=s.word, direction=direction, row=s.row + 1, col=s.col + 1,
                                    id=f"{numbers[s.row, s.col]}{direction[0].upper()}"))
    return Layout(grid=["".join(r) for r in cells], placements=placements)


def search(answers: Iterable[str], score: Score, seconds: float = 20.0, seed: int = 0) -> tuple[Layout | None, Stats]:
    """Like build, but also returns what the search did, for logs."""
    # Sorting makes the result independent of the order answers arrive in.
    words = sorted({a for a in answers if re.fullmatch(rf"[A-Z]{{3,{SIZE}}}", a)})
    if len(words) < WORDS:
        return None, Stats()
    s = _Search(words, score, seconds, seed)
    found = s.run()
    return (_layout(found) if found else None), s.stats


def build(answers: Iterable[str], score: Score, seconds: float = 20.0, seed: int = 0) -> Layout | None:
    """Find a 9x9 grid of exactly 8 connected words, or None if the search finds none.

    score gets 8 answers in alphabetical order; higher is better, and -inf forbids a set. It is
    maximised first; more crossings breaks ties. Answers that are not 3-9 letters A-Z are ignored,
    and no two words in a grid contain one another or are a simple plural.

    The same answers and seed give the same grid, as long as score is deterministic and the
    iteration budget ends the search. `seconds` is only a safety cap: if it is reached, the best
    grid so far is returned, and that can vary between runs (see Stats.timed_out).
    """
    return search(answers, score, seconds, seed)[0]
