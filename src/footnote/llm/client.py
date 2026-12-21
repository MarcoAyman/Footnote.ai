"""OpenAI-compatible chat client for Ollama and NVIDIA (plan 7.1, 7.2).

The request body is serialised once, sent as those exact bytes and recorded (dict + sha256). The API key is read
from `settings.secrets` and never reaches a record, repr, log or exception.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections.abc import Callable
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from footnote.llm.profiles import Profile
from footnote.settings import Settings, get_settings
from footnote.types import Provider, ProviderReason, utc_now_iso


class RecordedExchange(BaseModel):
    """The REQUEST / REPLY blocks stored in traces and run files."""

    provider: Provider
    url: str
    method: Literal["POST"] = "POST"
    headers: dict[str, str]  # Authorization is always "Bearer ****"
    body: dict[str, Any]
    body_sha256: str
    status: int | None
    response: dict[str, Any] | None
    error_code: str | None
    attempts: int
    started_at: str
    ms: int


class ChatResult(BaseModel):
    content: str
    reasoning: str | None
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    exchange: RecordedExchange


class ProviderError(Exception):
    """A provider call failed. `reason` says why; the message never contains the key."""

    def __init__(
        self,
        reason: ProviderReason,
        message: str = "",
        *,
        status: int | None = None,
        exchange: RecordedExchange | None = None,
    ) -> None:
        super().__init__(f"{reason.value}: {message}" if message else reason.value)
        self.reason = reason
        self.status = status
        self.exchange = exchange


_LOCAL_SEM: threading.BoundedSemaphore | None = None
_LOCAL_SEM_N = 0
_SEM_LOCK = threading.Lock()


def _local_semaphore(n: int) -> threading.BoundedSemaphore:
    """One process-wide semaphore: one local generation at a time (providers.local_concurrency)."""
    global _LOCAL_SEM, _LOCAL_SEM_N
    with _SEM_LOCK:
        if _LOCAL_SEM is None or _LOCAL_SEM_N != n:
            _LOCAL_SEM, _LOCAL_SEM_N = threading.BoundedSemaphore(n), n
        return _LOCAL_SEM


def _status_reason(status: int) -> ProviderReason:
    if status in (404, 410):
        return ProviderReason.RETIRED
    if status in (401, 403):
        return ProviderReason.KEY_INVALID
    if status in (402, 429):
        return ProviderReason.THROTTLED
    if 400 <= status < 500:  # 400/413/422 and the rest: retrying the same bytes cannot help
        return ProviderReason.BAD_REQUEST
    return ProviderReason.UNAVAILABLE


def _retry_after(resp: httpx.Response, fallback: float) -> float:
    raw = resp.headers.get("Retry-After")
    try:
        return max(0.0, min(float(raw), 60.0)) if raw is not None else fallback
    except ValueError:
        return fallback


class LLMClient:
    def __init__(
        self,
        profile: Profile,
        *,
        http: httpx.Client | None = None,
        settings: Settings | None = None,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int | None = None,
    ) -> None:
        self.profile = profile
        self.settings = settings or get_settings()
        self._http = http
        self._sleep = sleep
        self._max_attempts = max_attempts or self.settings.providers.max_attempts

    def __repr__(self) -> str:  # no secrets, ever
        return f"LLMClient(provider={self.profile.provider.value})"

    def _key(self) -> str | None:
        secret = self.settings.secrets.nvidia_api_key
        value = secret.get_secret_value() if secret is not None else None
        return value or None

    def build_body(
        self,
        messages: list[dict[str, Any]],
        model: str,
        thinking: bool,
        response_format: dict[str, Any] | None,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        """The exact JSON body `chat` sends; callers record it (no secrets: headers are separate)."""
        p = self.settings.providers
        reserve = self.profile.max_tokens + (self.profile.thinking_reserve if thinking else 0)
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": p.request_params.temperature,
            "seed": p.request_params.seed,
            "presence_penalty": p.request_params.presence_penalty,
            "max_tokens": max_tokens if max_tokens is not None else reserve,
            "reasoning_effort": p.reasoning_effort_on if thinking else p.reasoning_effort_off,
            "stream": False,
        }
        if response_format is not None:
            body["response_format"] = response_format
        return body

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        thinking: bool = False,
        response_format: dict[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        prof = self.profile
        model = model or prof.chat_models[0]
        body = self.build_body(messages, model, thinking, response_format, max_tokens)
        raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if prof.provider is Provider.NVIDIA:
            key = self._key()
            if key is None:
                raise ProviderError(ProviderReason.NO_KEY, "NVIDIA_API_KEY is not set")
            headers["Authorization"] = f"Bearer {key}"
        url = prof.base_url.rstrip("/") + "/chat/completions"
        t0 = time.monotonic()
        started = utc_now_iso()
        state: dict[str, Any] = {
            "model": model,
            "status": None,
            "response": None,
            "code": None,
            "attempts": 0,
        }

        def exchange() -> RecordedExchange:
            return RecordedExchange(
                provider=prof.provider,
                url=url,
                headers=prof.masked_headers(),
                body=json.loads(raw),
                body_sha256=hashlib.sha256(raw).hexdigest(),
                status=state["status"],
                response=state["response"],
                error_code=state["code"],
                attempts=state["attempts"],
                started_at=started,
                ms=int((time.monotonic() - t0) * 1000),
            )

        def fail(reason: ProviderReason, msg: str, code: str | None = None) -> ProviderError:
            state["code"] = code or reason.value
            return ProviderError(reason, msg, status=state["status"], exchange=exchange())

        sem = (
            _local_semaphore(self.settings.providers.local_concurrency)
            if prof.provider is Provider.OLLAMA
            else None
        )
        http = self._http or httpx.Client(timeout=self.settings.providers.timeout_s)
        try:
            if sem:
                sem.acquire()
            return self._attempts(http, url, raw, headers, state, fail, exchange)
        finally:
            if sem:
                sem.release()
            if self._http is None:
                http.close()

    def _attempts(
        self,
        http: httpx.Client,
        url: str,
        raw: bytes,
        headers: dict[str, str],
        state: dict[str, Any],
        fail: Callable[..., ProviderError],
        exchange: Callable[[], RecordedExchange],
    ) -> ChatResult:
        last: ProviderError | None = None
        for attempt in range(1, self._max_attempts + 1):
            state["attempts"] = attempt
            wait = 0.5 * attempt
            try:
                resp = http.post(url, content=raw, headers=headers, timeout=self.settings.providers.timeout_s)
            except httpx.HTTPError as exc:  # timeout, connect, read: the message is the type only
                state["status"] = None
                last = fail(ProviderReason.UNAVAILABLE, type(exc).__name__)
            else:
                state["status"] = resp.status_code
                if resp.status_code == 200:
                    return self._parse(resp, state, fail, exchange)
                reason = _status_reason(resp.status_code)
                last = fail(reason, f"HTTP {resp.status_code}")
                if (
                    reason not in (ProviderReason.THROTTLED, ProviderReason.UNAVAILABLE)
                    or resp.status_code == 402
                ):
                    raise last
                wait = _retry_after(resp, wait)
            if attempt < self._max_attempts:
                self._sleep(wait)
        assert last is not None
        raise last

    def _parse(self, resp, state, fail, exchange) -> ChatResult:
        try:
            data = resp.json()
            msg = data["choices"][0]["message"]
            content = msg.get("content") or ""
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise fail(ProviderReason.UNAVAILABLE, "bad_response", "bad_response") from None
        state["response"] = data
        usage = data.get("usage") or {}
        return ChatResult(
            content=content,
            reasoning=msg.get("reasoning") or msg.get("reasoning_content") or None,
            model=str(data.get("model") or state["model"]),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            exchange=exchange(),
        )
