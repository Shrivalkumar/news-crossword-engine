import json
from typing import Literal, Optional

import httpx
import openai
import pytest
from pydantic import BaseModel, Field

from crossword import llm

KEY = "gsk_supersecret123"


class Clue(BaseModel):
    answer: str = Field(pattern="^[A-Z]+$")
    kind: Literal["direct", "oblique"] = "direct"


class Clues(BaseModel):
    clues: list[Clue] = Field(min_length=1)
    note: Optional[str] = None


GOOD = '{"clues": [{"answer": "PARIS", "kind": "direct"}], "note": null}'


def ok(text=GOOD, finish="stop", prompt=100, completion=50):
    return httpx.Response(200, json={
        "id": "x", "object": "chat.completion", "created": 0, "model": "m",
        "choices": [{"index": 0, "finish_reason": finish, "message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}})


class Clock:
    def __init__(self):
        self.now, self.sleeps = 0.0, []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "ENV_PATH", tmp_path / ".env")
    for name in ("PLAYER_MODEL", "CREATOR_MODEL"):
        monkeypatch.delenv(name, raising=False)
    for name in ("GEMINI_API_KEY", "GROQ_API_KEY"):
        monkeypatch.setenv(name, KEY)


@pytest.fixture
def make(tmp_path):
    """An LLM whose real SDK client talks to a list of canned HTTP replies."""
    def build(*replies, role="creator"):
        queue, sent = list(replies), []

        def handle(request):
            sent.append(json.loads(request.content))
            reply = queue.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply

        config, clock = llm.ROLES[role], Clock()
        client = openai.OpenAI(api_key=KEY, base_url=config.base_url, max_retries=0,
                               http_client=httpx.Client(transport=httpx.MockTransport(handle)))
        model = llm.LLM(role, client=client, pacer=llm.Pacer(config, clock, clock.sleep), cache_dir=tmp_path / "c")
        model.sent, model.clock = sent, clock
        return model
    return build


def ask(model, **over):
    return model.json(**{"system": "s", "user": "u", "schema": Clues, "temperature": 0.2, **over})


def test_request_and_counters(make):
    model = make(ok())
    assert ask(model).clues[0].answer == "PARIS"
    request = model.sent[0]
    assert request["model"] == "openai/gpt-oss-120b"
    assert request["response_format"]["json_schema"]["strict"] is True
    assert request["max_completion_tokens"] == 4096
    assert (model.calls, model.prompt_tokens, model.completion_tokens, model.tokens) == (1, 100, 50, 150)


def test_schema_is_strict_safe():
    schema, strict = llm.provider_schema(Clues, array_bounds=False)
    clue = schema["properties"]["clues"]["items"]
    assert strict and "$defs" not in schema
    assert schema["required"] == ["clues", "note"] and clue["required"] == ["answer", "kind"]
    assert schema["additionalProperties"] is clue["additionalProperties"] is False
    assert "minItems" not in schema["properties"]["clues"]
    assert "minItems: 1" in schema["properties"]["clues"]["description"]
    assert "pattern" not in clue["properties"]["answer"] and "default" not in clue["properties"]["kind"]
    assert llm.provider_schema(Clues)[0]["properties"]["clues"]["minItems"] == 1

    class Loose(BaseModel):
        scores: dict[str, int]
    assert llm.provider_schema(Loose)[1] is False


def test_cache_resumes_without_a_key_and_salt_separates(make, monkeypatch, tmp_path):
    ask(make(ok()))
    monkeypatch.delenv("GROQ_API_KEY")
    fresh = llm.LLM("creator", cache_dir=tmp_path / "c")
    assert ask(fresh).clues[0].answer == "PARIS"
    assert (fresh.calls, fresh.cache_hits) == (0, 1)
    for change in ({"cache_salt": "2"}, {"temperature": 0.3}, {"user": "v"}):
        with pytest.raises(llm.LLMError, match="GROQ_API_KEY is not set"):
            ask(fresh, **change)
    assert KEY not in "".join(p.read_text() for p in (tmp_path / "c").iterdir())


def test_damaged_cache_is_ignored(make, tmp_path):
    ask(make(ok()))
    next((tmp_path / "c").iterdir()).write_text("{oops")
    model = make(ok())
    ask(model)
    assert model.calls == 1


def test_invalid_json_is_corrected_with_the_error(make):
    model = make(ok('{"clues": [{"answer": "paris"}]}'), ok("```json\n" + GOOD + "\n```"))
    ask(model)
    assert "clues.0.answer" in model.sent[1]["messages"][-1]["content"]
    assert model.sent[1]["messages"][-2]["role"] == "assistant"


def test_gives_up_on_bad_json_and_caches_nothing(make, tmp_path):
    bad_schema = httpx.Response(400, json={"error": {"message": "Generated JSON does not match", "code": "json_validate_failed"}})
    model = make(ok("nope"), ok(GOOD, finish="length"), bad_schema)
    with pytest.raises(llm.LLMError, match="no valid Clues"):
        ask(model)
    assert model.calls == 3 and not (tmp_path / "c").exists()


def test_waits_as_told_on_429_and_backs_off_on_5xx(make):
    model = make(httpx.Response(429, headers={"retry-after": "20"}, json={"error": {"message": "tokens per minute (TPM)"}}),
                 httpx.Response(429, json={"error": {"message": "Please try again in 1m2.5s"}}),
                 httpx.Response(503, text="busy"), httpx.ConnectError("down"), ok())
    ask(model)
    assert 20.5 in model.clock.sleeps and 63.0 in model.clock.sleeps
    assert 8.0 in model.clock.sleeps and 16.0 in model.clock.sleeps
    assert model.calls == 5


def test_gemini_retry_delay(make):
    body = [{"error": {"code": 429, "message": "quota", "details": [
        {"violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}, {"retryDelay": "34s"}]}}]
    model = make(httpx.Response(429, json=body), ok(), role="player")
    ask(model)
    assert 34.5 in model.clock.sleeps
    assert model.sent[0]["model"] == "gemini-3.5-flash-lite" and "max_completion_tokens" not in model.sent[0]


@pytest.mark.parametrize("reply", [
    httpx.Response(429, json={"error": {"message": "Rate limit reached on tokens per day (TPD): try again in 9m"}}),
    httpx.Response(429, json=[{"error": {"details": [
        {"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}, {"retryDelay": "5s"}]}}]),
    httpx.Response(429, headers={"retry-after": "7200"}, json={"error": {"message": "slow down"}}),
])
def test_daily_quota_raises_at_once(make, reply):
    model = make(reply)
    with pytest.raises(llm.LLMQuotaExhausted):
        ask(model)
    assert model.calls == 1 and model.clock.sleeps == []


def test_errors_never_carry_the_key(make):
    model = make(httpx.Response(401, json={"error": {"message": f"Invalid API Key {KEY} for org_abc1"}}))
    with pytest.raises(llm.LLMError) as caught:
        ask(model)
    assert KEY not in str(caught.value) and "org_abc1" not in str(caught.value)
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    assert model.calls == 1


def test_gives_up_after_repeated_server_errors(make):
    model = make(*[httpx.Response(500, text="x") for _ in range(llm.NETWORK_ATTEMPTS)])
    with pytest.raises(llm.LLMError, match="still failing"):
        ask(model)


def test_pacing_by_requests_and_tokens(make):
    model = make(ok(), ok(prompt=5000, completion=2000), ok())
    ask(model)
    ask(model, user="b")
    assert model.clock.now == pytest.approx(60 / 9)
    ask(model, user="c")  # the 7000 tokens just spent must age out first
    assert model.clock.now >= 60 + 60 / 9


def test_output_room_shrinks_for_a_long_prompt(make):
    model = make(ok())
    ask(model, user="word " * 4000)
    assert 1024 <= model.sent[0]["max_completion_tokens"] < 4096


def test_dotenv_and_precedence(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("# note\nexport A_KEY='quo#ted'\nB_KEY=plain # why\nC_KEY=\nCREATOR_MODEL=other/model\nGROQ_API_KEY=file\n")
    assert [llm.env(n) for n in ("A_KEY", "B_KEY", "C_KEY", "D_KEY")] == ["quo#ted", "plain", "", ""]
    assert llm.env("GROQ_API_KEY") == KEY
    assert llm.LLM("creator").model == "other/model"
    with pytest.raises(ValueError):
        llm.LLM("referee")
