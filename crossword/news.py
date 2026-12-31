"""One day of Guardian news, sorted into the topics the personas care about."""
from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import requests

from .llm import env, write_atomic
from .models import Article, Topic

API_URL = "https://content.guardianapis.com/search"
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "news"
PAGE_SIZE = 100
ATTEMPTS = 4

# About 4.7k tokens for ten full bodies plus 0.7k for all 36 headlines, which leaves room for the
# clues and instructions in an 8k-token prompt.
BODY_WORDS = 350
MIN_WORDS = 120
TOPIC_CAP: dict[Topic, int] = {"sports": 10, "entertainment": 10, "current_affairs": 10, "other": 6}

SECTION_TOPIC: dict[str, Topic] = {
    **dict.fromkeys(["sport", "football"], "sports"),
    **dict.fromkeys(["film", "music", "tv-and-radio", "culture", "stage", "books", "artanddesign", "games"],
                    "entertainment"),
    **dict.fromkeys(["politics", "business", "technology", "world", "uk-news", "us-news", "australia-news",
                     "law", "media", "money"], "current_affairs"),
    **dict.fromkeys(["science", "environment", "education", "society", "global-development"], "other"),
}
# For a section not listed above. Opinion and Lifestyle are left out: they are not news.
PILLAR_TOPIC: dict[str, Topic] = {"Sport": "sports", "Arts": "entertainment", "News": "other"}

SKIP_SECTIONS = {"crosswords", "commentisfree", "info", "help", "theguardian", "theobserver", "membership"}
SKIP_TONES = {"tone/minutebyminute", "tone/letters", "tone/comment", "tone/editorials",
              "tone/advertisement-features", "tone/sponsoredfeatures"}
SKIP_TITLE = re.compile(
    r"^corrections and clarifications|\bcrossword\b|\bquiz\b|^letters?:|\| letters?$"
    r"|[-–—] (?:live|as it happened|video|podcast|in pictures|letters?)\b[^|]*$",
    re.IGNORECASE,
)


class NewsError(RuntimeError):
    """The day's news could not be fetched. Never contains the key."""


def fetch_day(day: str) -> list[Article]:
    """Articles first published on `day` (YYYY-MM-DD, UTC), from the cache when it is there."""
    try:
        wanted = date.fromisoformat(day)
    except ValueError:
        wanted = None
    if wanted is None or wanted.isoformat() != day:
        raise NewsError(f"Day must look like 2026-12-21, got {day!r}")

    path = CACHE_DIR / f"{day}.json"
    if path.is_file():
        try:
            return [Article.model_validate(item) for item in json.loads(path.read_text(encoding="utf-8"))]
        except ValueError:
            raise NewsError(f"{path} is damaged. Delete it to fetch the day again.") from None

    today = _today()
    if wanted >= today:  # a partial day would differ between runs, making comparisons unfair
        raise NewsError(f"{day} is not over yet in UTC. Try again after 05:30 IST the next morning.")
    key = env("GUARDIAN_API_KEY")
    if not key:
        raise NewsError("GUARDIAN_API_KEY is not set. Get a free developer key at "
                        "https://open-platform.theguardian.com/access and add it to .env")

    articles = select(_download(day, key), day)
    if not articles:
        raise NewsError(f"The Guardian returned no usable articles for {day}")
    write_atomic(path, json.dumps([a.model_dump() for a in articles], ensure_ascii=False, indent=1) + "\n")
    return articles


def select(items: list[dict[str, Any]], day: str) -> list[Article]:
    """Filter raw API results and pick a capped, balanced and repeatable set per topic."""
    pools: dict[Topic, dict[str, list[tuple[tuple, Article]]]] = defaultdict(lambda: defaultdict(list))
    seen = set()
    for item in items:
        topic = _topic(item)
        published = item.get("webPublicationDate", "")
        body = (item.get("fields") or {}).get("bodyText", "")
        length = len(body.split())
        if topic is None or not published.startswith(day) or length < MIN_WORDS or item["id"] in seen:
            continue
        seen.add(item["id"])
        article = Article(id=item["id"], title=clean_title(item["webTitle"]), url=item["webUrl"],
                          published_date=day, topic=topic, body=trim(body))
        # Articles that fill the word limit first, then the earliest.
        rank = (-min(length, BODY_WORDS), published, article.id)
        pools[topic][item.get("sectionId", "")].append((rank, article))

    chosen: list[Article] = []
    for topic, cap in TOPIC_CAP.items():
        # Take one from each section in turn, so a busy section cannot fill the topic.
        sections = sorted(pools[topic].items(), key=lambda pair: (-len(pair[1]), pair[0]))
        queues = [[article for _, article in sorted(entries, key=lambda e: e[0])] for _, entries in sections]
        picked: list[Article] = []
        while len(picked) < cap and any(queues):
            picked += [queue.pop(0) for queue in queues if queue]
        chosen += picked[:cap]
    return chosen


def clean_title(title: str) -> str:
    """Drop endings such as ' | Football' or ' | Jane Doe', but keep 'Football Daily | Big story'."""
    title = " ".join(title.split())
    while " | " in title:
        head, tail = title.rsplit(" | ", 1)
        if len(head.split()) < 4 or len(tail.split()) > 5:
            break
        title = head.strip()
    return title


def trim(body: str, limit: int = BODY_WORDS) -> str:
    """At most `limit` words, ending on a full sentence when one ends near the limit."""
    words = body.split()
    text = " ".join(words[:limit])
    if len(words) > limit:
        ends = [m.end() for m in re.finditer(r"[.!?][\"'”’)]*(?=\s|$)", text)]
        if ends and ends[-1] > len(text) * 0.8:
            text = text[: ends[-1]]
    return text


def _topic(item: dict[str, Any]) -> Topic | None:
    """The article's topic, or None when it is not a news article we can use."""
    section = item.get("sectionId", "")
    tones = {tag.get("id") for tag in item.get("tags") or []}
    if item.get("type") != "article" or section in SKIP_SECTIONS or tones & SKIP_TONES:
        return None
    if SKIP_TITLE.search(item.get("webTitle", "")):
        return None
    return SECTION_TOPIC.get(section) or PILLAR_TOPIC.get(item.get("pillarName", ""))


def _download(day: str, key: str) -> list[dict[str, Any]]:
    params = {"from-date": day, "to-date": day, "use-date": "published", "order-by": "oldest",
              "show-fields": "bodyText", "show-tags": "tone", "page-size": PAGE_SIZE, "api-key": key}
    items: list[dict[str, Any]] = []
    page = pages = 1
    while page <= pages:
        response = _get({**params, "page": page})
        items += response.get("results", [])
        pages = response.get("pages", 1)
        page += 1
    return items


def _get(params: dict[str, Any]) -> dict[str, Any]:
    """One page. Errors name the cause only: the request URL carries the key."""
    problem = ""
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2**attempt)
        try:
            reply = requests.get(API_URL, params=params, timeout=30)
            payload = reply.json() if reply.status_code == 200 else {}
        except requests.RequestException as error:
            problem = f"network problem ({type(error).__name__})"
            continue
        if reply.status_code == 200:
            return payload["response"]
        if reply.status_code in (401, 403):
            raise NewsError("The Guardian rejected GUARDIAN_API_KEY. Check the key in .env")
        problem = f"HTTP {reply.status_code}"
        if reply.status_code != 429 and reply.status_code < 500:
            break
    raise NewsError(f"Guardian request failed: {problem}")


def _today() -> date:
    return datetime.now(timezone.utc).date()
