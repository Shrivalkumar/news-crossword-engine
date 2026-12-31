"""Shared data contracts. Every module talks through these types."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Topic = Literal["sports", "entertainment", "current_affairs", "other"]
Persona = Literal["sports_fan", "entertainment_fan", "current_affairs_fan"]
Direction = Literal["across", "down"]

PERSONAS: tuple[Persona, ...] = ("sports_fan", "entertainment_fan", "current_affairs_fan")
MISS_LIMIT: dict[str, int] = {"sports_fan": 3, "entertainment_fan": 4, "current_affairs_fan": 6}
HOME_TOPIC: dict[str, Topic] = {
    "sports_fan": "sports",
    "entertainment_fan": "entertainment",
    "current_affairs_fan": "current_affairs",
}
SIZE, WORDS = 9, 8


class Article(BaseModel):
    id: str
    title: str
    url: str
    published_date: str  # YYYY-MM-DD
    topic: Topic
    body: str  # plain text, trimmed to a fixed number of words


class Candidate(BaseModel):
    """An answer the creator could use, before it has a place in a grid."""
    answer: str  # A-Z only, 3 to 9 letters
    clue: str
    article_id: str
    topic: Topic
    depth: Literal["headline", "body"]  # computed by code: is the answer in the title?
    style: Literal["direct", "oblique"]


class Placement(BaseModel):
    answer: str
    direction: Direction
    row: int  # 1-based
    col: int  # 1-based
    id: str  # standard crossword id such as "3A"


class Layout(BaseModel):
    grid: list[str]
    placements: list[Placement]


class ClueView(BaseModel):
    """All the player may know about a word. Deliberately has no answer field."""
    id: str
    direction: Direction
    length: int
    clue: str
    pattern: str  # e.g. "_A__E_": letters fixed by words already solved


class Attempt(BaseModel):
    word: str
    guess: str  # "" when the player has no answer
    pattern: str = ""  # what was visible when guessing


class Play(BaseModel):
    persona: Persona
    attempts: list[Attempt] = Field(default_factory=list)
    gave_up: bool = False
    words_solved: int = 0
