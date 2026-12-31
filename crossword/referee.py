"""The referee: the only object that holds a puzzle's answers while it is played.

It shows ClueViews, takes one guess per word, and says only "right" or "wrong".
Its rules mirror check_puzzle.py: any guess that is not the answer (blank included)
is a miss, a solve resets the streak, and play stops when the streak hits the limit.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from pydantic import BaseModel, Field

from .models import MISS_LIMIT, Attempt, ClueView, Direction, Persona, Play

UNKNOWN = "_"
Cell = tuple[int, int]


class PuzzleWord(BaseModel):
    """A placed word with its answer. Goes to the Referee and nowhere else."""

    id: str = Field(pattern=r"^\d+[AD]$")
    direction: Direction
    row: int = Field(ge=1)  # 1-based
    col: int = Field(ge=1)  # 1-based
    answer: str = Field(pattern=r"^[A-Z]{3,9}$", repr=False)
    clue: str

    def cells(self) -> list[Cell]:
        dr, dc = (0, 1) if self.direction == "across" else (1, 0)
        return [(self.row + i * dr, self.col + i * dc) for i in range(len(self.answer))]


def normalise(guess: str) -> str:
    """Upper-case A-Z only: "Café au lait" -> "CAFEAULAIT"."""
    decomposed = unicodedata.normalize("NFKD", guess)
    return re.sub(r"[^A-Z]", "", decomposed.upper())


class Referee:
    """One persona's game on one puzzle. Create a new one for every game."""

    def __init__(self, persona: Persona, words: Iterable[PuzzleWord]) -> None:
        # Usual reading order (across then down, by number), so the creator's own
        # ordering of the words cannot tell the player anything.
        ordered = sorted(words, key=lambda w: (w.direction, int(w.id[:-1])))
        self.__words = {w.id: w for w in ordered}
        if len(self.__words) != len(ordered):
            raise ValueError("word ids must be unique")
        letters: dict[Cell, str] = {}
        for word in ordered:
            for cell, letter in zip(word.cells(), word.answer):
                if letters.setdefault(cell, letter) != letter:
                    raise ValueError(f"{word.id} disagrees with a crossing word at {cell}")
        self.__fixed: dict[Cell, str] = {}  # letters of solved words only
        self._persona = persona
        self._limit = MISS_LIMIT[persona]
        self._attempts: list[Attempt] = []
        self._solved = 0
        self._streak = 0

    @property
    def gave_up(self) -> bool:
        return self._streak >= self._limit

    @property
    def finished(self) -> bool:
        return self.gave_up or len(self._attempts) == len(self.__words)

    def open_clues(self) -> list[ClueView]:
        """What the player may see of each word it has not attempted yet."""
        attempted = {a.word for a in self._attempts}
        return [self._view(w) for w in self.__words.values() if w.id not in attempted]

    def _view(self, word: PuzzleWord) -> ClueView:
        return ClueView(
            id=word.id,
            direction=word.direction,
            length=len(word.answer),
            clue=word.clue,
            pattern="".join(self.__fixed.get(cell, UNKNOWN) for cell in word.cells()),
        )

    def mark(self, word_id: str, guess: str) -> bool:
        """Record the one attempt at a word; return whether it was right."""
        if self.finished:
            raise ValueError("the game is over")
        if word_id not in self.__words:
            raise ValueError(f"no such word: {word_id}")
        if any(a.word == word_id for a in self._attempts):
            raise ValueError(f"{word_id} was already attempted")
        word = self.__words[word_id]
        guess = normalise(guess)
        self._attempts.append(
            Attempt(word=word_id, guess=guess, pattern=self._view(word).pattern)
        )
        right = guess == word.answer
        if right:
            self._solved += 1
            self._streak = 0
            self.__fixed.update(zip(word.cells(), word.answer))
        else:
            self._streak += 1
        return right

    def play(self) -> Play:
        """The finished game, in the form the puzzle file needs."""
        if not self.finished:
            raise ValueError("the game is not finished")
        return Play(
            persona=self._persona,
            attempts=[a.model_copy() for a in self._attempts],
            gave_up=self.gave_up,
            words_solved=self._solved,
        )
