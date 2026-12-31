"""One small LLM client for both agents: schema-checked JSON, pacing, retries and a disk cache.

Both providers speak the OpenAI chat API, so a role is only a base URL, a key and its limits.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, TypeVar

import openai
from pydantic import BaseModel, ValidationError

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
CACHE_DIR = ROOT / "data" / "llm_cache"

JSON_ATTEMPTS = 3  # first answer plus two corrections
NETWORK_ATTEMPTS = 6  # per request: rate limits, 5xx and dropped connections
MAX_WAIT = 300.0  # a longer wait than this is a spent quota, not pacing
TYPICAL_OUTPUT = 1500  # tokens assumed for a reply until we have seen one

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """A request that cannot succeed as sent. Never contains a key."""


class LLMBadReply(LLMError):
    """The model answered, but never in a usable form (or a safety filter blocked it)."""


class LLMQuotaExhausted(LLMError):
    """The daily quota is spent. Finished calls are cached, so rerunning later resumes."""


@dataclass(frozen=True)
class Role:
    base_url: str
    key_name: str
    key_url: str
    model_name: str  # env var that overrides the model
    default_model: str
    per_minute: int
    tokens_per_minute: int | None = None
    max_output: int | None = None
    reasoning_effort: str | None = None
    array_bounds: bool = True  # does the schema mode accept minItems / maxItems?


ROLES: dict[str, Role] = {
    "player": Role(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        key_name="GEMINI_API_KEY",
        key_url="https://aistudio.google.com/apikey",
        model_name="PLAYER_MODEL",
        default_model="gemini-3.5-flash-lite",
        per_minute=14,
    ),
    "creator": Role(
        base_url="https://api.groq.com/openai/v1",
        key_name="GROQ_API_KEY",
        key_url="https://console.groq.com/keys",
        model_name="CREATOR_MODEL",
        default_model="openai/gpt-oss-120b",
        per_minute=9,
        tokens_per_minute=8000,
        # Groq's default is 1024 including reasoning, which cuts longer JSON short.
        max_output=4096,
        reasoning_effort="low",  # reasoning is billed against the same 8k tokens a minute
        array_bounds=False,
    ),
}


def env(name: str) -> str:
    """A setting from the real environment, else from .env, else ''."""
    return os.environ.get(name, "").strip() or _read_dotenv(ENV_PATH).get(name, "")


def _read_dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().removeprefix("export ")
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in ("'", '"') and value.find(value[0], 1) > 0:
            value = value[1 : value.find(value[0], 1)]
        else:
            value = re.split(r"(?:^|\s)#", value, maxsplit=1)[0].strip()
        values[name.strip()] = value
    return values


class Pacer:
    """Keeps one role under its requests and tokens per minute."""

    def __init__(self, role: Role, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.gap = 60.0 / role.per_minute
        self.token_limit = role.tokens_per_minute
        self.clock, self.sleep = clock, sleep
        self.last_sent: float | None = None
        self.spent: deque[tuple[float, int]] = deque()
        self.lock = threading.Lock()

    def wait(self, expected_tokens: int) -> None:
        with self.lock:
            if self.last_sent is not None:
                self._pause(self.last_sent + self.gap - self.clock())
            if self.token_limit:
                while self.spent:
                    age = self.clock() - self.spent[0][0]
                    if age >= 60:
                        self.spent.popleft()
                    elif sum(n for _, n in self.spent) + expected_tokens > self.token_limit:
                        self._pause(60 - age + 0.05)
                    else:
                        break
            self.last_sent = self.clock()

    def record(self, tokens: int) -> None:
        with self.lock:
            self.spent.append((self.clock(), tokens))

    def _pause(self, seconds: float) -> None:
        if seconds > 0:
            self.sleep(seconds)


_PACERS = {name: Pacer(role) for name, role in ROLES.items()}


class LLM:
    """`LLM("creator").json(system, user, Schema, temperature)` returns a validated Schema."""

    def __init__(self, role: Literal["creator", "player"], *, client: Any = None,
                 pacer: Pacer | None = None, cache_dir: Path | None = None):
        if role not in ROLES:
            raise ValueError(f"role must be one of {sorted(ROLES)}, got {role!r}")
        self.role = role
        self.config = ROLES[role]
        self.model = env(self.config.model_name) or self.config.default_model
        self.calls = 0  # requests sent, including ones that failed
        self.cache_hits = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0  # includes reasoning
        self._client = client
        self._pacer = pacer or _PACERS[role]
        self._cache_dir = cache_dir or CACHE_DIR
        self._output_guess = TYPICAL_OUTPUT

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def json(self, system: str, user: str, schema: type[T], temperature: float,
             cache_salt: str = "") -> T:
        """Ask for one `schema` object. Change `cache_salt` to get a fresh answer to the same prompt."""
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        path = self._cache_path(messages, schema, temperature, cache_salt)
        cached = _read_cache(path, schema)
        if cached is not None:
            self.cache_hits += 1
            return cached

        wire_schema, strict = provider_schema(schema, self.config.array_bounds)
        request = {
            "model": self.model,
            "temperature": temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "strict": strict, "schema": wire_schema},
            },
        }
        if self.config.reasoning_effort:
            request["reasoning_effort"] = self.config.reasoning_effort

        problem = ""
        for _ in range(JSON_ATTEMPTS):
            text, problem = self._complete({**request, "messages": messages})
            if not problem:
                try:
                    result = schema.model_validate_json(_strip_fence(text))
                except ValidationError as error:
                    problem = _describe(error)
                else:
                    _write_cache(path, {"model": self.model, "response": result.model_dump(mode="json", by_alias=True)})
                    return result
            retry = f"That reply was not usable: {problem}\nReturn the whole corrected JSON object and nothing else."
            messages = messages[:2] + ([{"role": "assistant", "content": text[:4000]}] if text else [])
            messages.append({"role": "user", "content": retry})
        raise LLMBadReply(f"{self.model} gave no valid {schema.__name__} in {JSON_ATTEMPTS} attempts. Last problem: {problem}")

    # -- one request -----------------------------------------------------------------

    def _complete(self, request: dict[str, Any]) -> tuple[str, str]:
        """Send one request, riding out temporary failures. Returns (text, problem)."""
        client = self._client = self._client or self._connect()
        prompt_guess = len(json.dumps([request["messages"], request["response_format"]])) // 4
        if self.config.max_output:
            room = (self.config.tokens_per_minute or 10**9) - prompt_guess - 200
            request["max_completion_tokens"] = max(1024, min(self.config.max_output, room))

        failure = ""
        for attempt in range(NETWORK_ATTEMPTS):
            self._pacer.wait(prompt_guess + self._output_guess)
            self.calls += 1
            try:
                reply = client.chat.completions.create(**request)
            except (openai.APIStatusError, openai.APIConnectionError) as error:
                # Raise ours after this block, so the SDK error (which holds the request
                # and its Authorization header) is not chained to it.
                caught: Exception = error
            else:
                return self._read(reply)

            wait, failure, fatal = self._triage(caught, attempt)
            del caught
            if fatal is not None:
                raise fatal
            if wait is None:
                return "", failure
            if attempt < NETWORK_ATTEMPTS - 1:
                self._pacer.sleep(wait)
        raise LLMError(f"{self.model}: still failing after {NETWORK_ATTEMPTS} tries. {failure}")

    def _connect(self) -> openai.OpenAI:
        key = env(self.config.key_name)
        if not key:
            raise LLMError(f"{self.config.key_name} is not set. Get a free key at {self.config.key_url} and add it to .env")
        # Retries live here, not in the SDK, so every request is paced and counted.
        return openai.OpenAI(api_key=key, base_url=self.config.base_url, max_retries=0, timeout=120)

    def _read(self, reply: Any) -> tuple[str, str]:
        if reply.usage:
            prompt = reply.usage.prompt_tokens or 0
            completion = max((reply.usage.total_tokens or 0) - prompt, reply.usage.completion_tokens or 0)
            self.prompt_tokens += prompt
            self.completion_tokens += completion
            self._output_guess = max(500, completion)
            self._pacer.record(prompt + completion)
        choice = reply.choices[0] if reply.choices else None
        text = (choice.message.content or "") if choice and choice.message else ""
        if choice and choice.finish_reason == "length":
            return text, "it was cut off by the output limit; be briefer."
        return text, "" if text else "it was empty."

    def _triage(self, error: Exception, attempt: int) -> tuple[float | None, str, LLMError | None]:
        """Sort a failure into (seconds to wait, note, error to raise).

        A wait of None with no error means the model wrote bad JSON and should be asked again.
        """
        backoff = min(60.0, 2.0 * 2**attempt)
        if not isinstance(error, openai.APIStatusError):
            return backoff, f"Could not reach the provider ({type(error).__name__}).", None

        status, body = error.status_code, _body(error)
        note = f"HTTP {status}: {self._redact(body)[:300]}"
        if status == 429:
            wait = _retry_after(error, body)
            daily = re.search(r"per\s?day|\b[TR]PD\b|\blimit: 0\b", body, re.IGNORECASE)
            if daily or (wait or 0) > MAX_WAIT:
                return None, note, LLMQuotaExhausted(
                    f"{self.model}: daily quota is spent. Rerun later; finished calls are cached. {note}")
            return (backoff if wait is None else wait + 0.5), note, None
        if status >= 500 or status == 408:
            return max(backoff, min(_retry_after(error, body) or 0, MAX_WAIT)), note, None
        if status == 400 and re.search(r"json_validate_failed|Generated JSON|Failed to generate JSON", body):
            return None, "it did not match the JSON schema.", None
        if status == 413:
            note = f"The prompt is too big for the per-minute token limit; shorten it. {note}"
        return None, note, LLMError(f"{self.model}: {note}")

    def _redact(self, text: str) -> str:
        key = env(self.config.key_name)
        if key:
            text = text.replace(key, "[key]")
        return re.sub(r"\b(gsk_|AIza|AQ\.|org_)[\w.-]+", "[redacted]", text)

    def _cache_path(self, messages: list, schema: type[BaseModel], temperature: float, salt: str) -> Path:
        identity = [self.model, self.config.reasoning_effort, messages, schema.__name__,
                    schema.model_json_schema(), float(temperature), salt]
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return self._cache_dir / f"{digest}.json"


# -- schema ---------------------------------------------------------------------------

_BOUNDS = ("minItems", "maxItems")
_UNSUPPORTED = ("minLength", "maxLength", "pattern", "format", "minimum", "maximum", "exclusiveMinimum",
                "exclusiveMaximum", "multipleOf", "uniqueItems", "minProperties", "maxProperties")


def provider_schema(schema: type[BaseModel], array_bounds: bool = True) -> tuple[dict[str, Any], bool]:
    """The schema in the subset strict modes accept, and whether strict mode can be used.

    Every field becomes required and objects are closed. Limits the provider cannot enforce move
    into the description so the model still sees them; pydantic enforces them on the reply.
    """
    raw = schema.model_json_schema()
    definitions = raw.pop("$defs", {})
    strict = True

    def convert(node: Any, parents: tuple[str, ...] = ()) -> Any:
        nonlocal strict
        if not isinstance(node, dict):
            return node
        node = copy.deepcopy(node)
        if "$ref" in node:
            name = node.pop("$ref").rsplit("/", 1)[-1]
            if name in parents:
                raise ValueError(f"{schema.__name__} is recursive, which is not supported")
            node, parents = {**copy.deepcopy(definitions[name]), **node}, parents + (name,)
        node.pop("default", None)
        node.pop("title", None)
        node.pop("discriminator", None)
        if "const" in node:
            node["enum"] = [node.pop("const")]
        if "oneOf" in node:
            node["anyOf"] = node.pop("oneOf")
        moved = _UNSUPPORTED if array_bounds else _UNSUPPORTED + _BOUNDS
        limits = [f"{key}: {node.pop(key)}" for key in moved if key in node]
        if limits:
            node["description"] = f"{node.get('description', '')} ({', '.join(limits)})".strip()
        if node.get("type") == "object":
            if isinstance(node.get("additionalProperties"), dict):  # dict[str, X]
                strict = False
                node["additionalProperties"] = convert(node["additionalProperties"], parents)
            else:
                node["additionalProperties"] = False
            node["properties"] = {k: convert(v, parents) for k, v in node.get("properties", {}).items()}
            node["required"] = list(node["properties"])
        if "items" in node:
            node["items"] = convert(node["items"], parents)
        for key in ("anyOf", "prefixItems"):
            if key in node:
                node[key] = [convert(option, parents) for option in node[key]]
        return node

    return convert(raw), strict


# -- small helpers ----------------------------------------------------------------------

def _body(error: openai.APIStatusError) -> str:
    try:
        return error.response.text or str(error.message)
    except Exception:  # a body that was never read
        return str(error.message)


def _retry_after(error: openai.APIStatusError, body: str) -> float | None:
    header = error.response.headers.get("retry-after", "")
    if re.fullmatch(r"\d+(\.\d+)?", header):
        return float(header)
    # Gemini: "retryDelay": "34s". Groq: "Please try again in 7m12.5s" (or 340ms).
    found = re.search(r'(?:retryDelay"?\s*:\s*"|(?:try again|retry) in )((?:[\d.]+(?:ms|h|m|s)\s*)+)', body)
    if not found:
        return None
    unit = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}
    return sum(float(n) * unit[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", found[1]))


def _describe(error: ValidationError) -> str:
    problems = [f"{'.'.join(map(str, e['loc'])) or 'reply'}: {e['msg']}" for e in error.errors(include_url=False)]
    return "; ".join(problems[:8])[:800]


def _strip_fence(text: str) -> str:
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.DOTALL)
    return fenced[1] if fenced else text


def _read_cache(path: Path, schema: type[T]) -> T | None:
    try:
        return schema.model_validate(json.loads(path.read_text(encoding="utf-8"))["response"])
    except (OSError, ValueError, KeyError, TypeError):  # missing or damaged: ask again
        return None


def _write_cache(path: Path, record: dict[str, Any]) -> None:
    write_atomic(path, json.dumps(record, ensure_ascii=False, indent=1))


def write_atomic(path: Path, text: str) -> None:
    """Write through a temporary file, so an interrupted run never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    partial.write_text(text, encoding="utf-8")
    partial.replace(path)
