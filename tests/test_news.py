import json
from datetime import date

import pytest
import requests

from crossword import llm, news

DAY = "2026-12-21"
KEY = "guardian-secret"


def item(n, section="world", **over):
    base = {"id": f"{section}/{n}", "type": "article", "sectionId": section, "pillarName": "News",
            "webPublicationDate": f"{DAY}T10:00:00Z", "webTitle": f"Story number {n} from {section}",
            "webUrl": f"https://www.theguardian.com/{section}/{n}",
            "fields": {"bodyText": "Some words here. " * 200}, "tags": []}
    return {**base, **over}


class Reply:
    def __init__(self, status, response=None):
        self.status_code, self.response = status, response

    def json(self):
        return {"response": self.response}


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(news, "CACHE_DIR", tmp_path / "news")
    monkeypatch.setattr(llm, "ENV_PATH", tmp_path / "none.env")
    monkeypatch.setattr(news, "_today", lambda: date(2026, 12, 31))
    monkeypatch.setattr(news.time, "sleep", lambda s: None)
    monkeypatch.setenv("GUARDIAN_API_KEY", KEY)


def serve(monkeypatch, *replies):
    queue, sent = list(replies), []

    def get(url, params, timeout):
        sent.append(params)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(news.requests, "get", get)
    return sent


def test_pages_are_joined_and_cached(monkeypatch):
    sent = serve(monkeypatch, Reply(200, {"pages": 2, "results": [item(1)]}),
                 Reply(200, {"pages": 2, "results": [item(2, "football")]}))
    first = news.fetch_day(DAY)
    assert [p["page"] for p in sent] == [1, 2]
    assert sent[0]["from-date"] == sent[0]["to-date"] == DAY and sent[0]["use-date"] == "published"
    assert {a.topic for a in first} == {"sports", "current_affairs"}
    monkeypatch.delenv("GUARDIAN_API_KEY")
    assert news.fetch_day(DAY) == first  # no key and no requests left
    assert KEY not in (news.CACHE_DIR / f"{DAY}.json").read_text()


@pytest.mark.parametrize("section,pillar,topic", [
    ("sport", "Sport", "sports"), ("tv-and-radio", "Arts", "entertainment"),
    ("us-news", "News", "current_affairs"), ("science", "News", "other"),
    ("brand-new", "News", "other"), ("brand-new", "Arts", "entertainment"),
    ("food", "Lifestyle", None), ("commentisfree", "Opinion", None), ("crosswords", "Lifestyle", None),
])
def test_topics(section, pillar, topic):
    assert news._topic(item(1, section, pillarName=pillar)) == topic


@pytest.mark.parametrize("over", [
    {"type": "liveblog"}, {"type": "gallery"}, {"type": "video"},
    {"tags": [{"id": "tone/letters"}]}, {"webTitle": "Corrections and clarifications"},
    {"webTitle": "Storm hits the coast – video"}, {"webTitle": "Can you pass our news quiz?"},
    {"webPublicationDate": "2026-12-22T00:00:00Z"}, {"fields": {"bodyText": "Too short."}}, {"fields": {}},
])
def test_unusable_items_are_skipped(over):
    assert news.select([item(1, **over)], DAY) == []


def test_ordinary_titles_with_similar_words_are_kept():
    for title in ("Nurses vote to live with new pay deal", "Letters from the front found in attic"):
        assert news.select([item(1, webTitle=title)], DAY)


def test_selection_is_capped_balanced_and_repeatable():
    items = [item(n) for n in range(40)] + [item(n, "politics") for n in range(3)]
    items += [item(n, "science") for n in range(9)]
    picked = news.select(items, DAY)
    assert picked == news.select(items[::-1], DAY)
    topics = [a.topic for a in picked]
    assert topics.count("current_affairs") == 10 and topics.count("other") == 6
    assert sum(a.id.startswith("politics") for a in picked) == 3


@pytest.mark.parametrize("raw,clean", [
    ("United beat City in late drama | Football", "United beat City in late drama"),
    ("United beat City in late drama | Jane Doe | Premier League", "United beat City in late drama"),
    ("Football Daily | United and a very long night", "Football Daily | United and a very long night"),
    ("Plain title", "Plain title"),
])
def test_clean_title(raw, clean):
    assert news.clean_title(raw) == clean


def test_trim():
    text = news.trim("One two three four. " * 200)
    assert 300 < len(text.split()) <= news.BODY_WORDS and text.endswith(".")
    assert news.trim("short body") == "short body"


def test_unfinished_day_is_refused(monkeypatch):
    monkeypatch.setattr(news, "_today", lambda: date(2026, 12, 21))
    serve(monkeypatch, Reply(200, {"pages": 1, "results": [item(1)]}))
    with pytest.raises(news.NewsError, match="not over yet"):
        news.fetch_day(DAY)
    assert not news.CACHE_DIR.exists()


def test_clear_errors(monkeypatch):
    for bad in ("21-12-2026", "20261221", "2027-01-01"):
        with pytest.raises(news.NewsError):
            news.fetch_day(bad)
    monkeypatch.delenv("GUARDIAN_API_KEY")
    with pytest.raises(news.NewsError, match="GUARDIAN_API_KEY is not set"):
        news.fetch_day(DAY)


def test_retries_then_hides_the_key(monkeypatch):
    leaky = requests.ConnectionError(f"failed: {news.API_URL}?api-key={KEY}")
    serve(monkeypatch, leaky, Reply(503), Reply(200, {"pages": 1, "results": [item(1)]}))
    assert news.fetch_day(DAY)
    serve(monkeypatch, *[leaky] * news.ATTEMPTS)
    with pytest.raises(news.NewsError) as caught:
        news.fetch_day("2026-12-20")
    assert KEY not in str(caught.value) and caught.value.__context__ is None
    serve(monkeypatch, Reply(401))
    with pytest.raises(news.NewsError, match="rejected"):
        news.fetch_day("2026-12-20")


def test_empty_day_is_an_error_and_not_cached(monkeypatch):
    serve(monkeypatch, Reply(200, {"pages": 1, "results": []}))
    with pytest.raises(news.NewsError, match="no usable articles"):
        news.fetch_day(DAY)
    assert not news.CACHE_DIR.exists()
