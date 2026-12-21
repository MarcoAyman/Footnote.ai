"""LLMClient against mocked HTTP (respx): 200, 410, 401, 429, 5xx, timeout, masking."""

import hashlib
import json
import logging

import httpx
import pytest
import respx

from footnote.llm.client import LLMClient, ProviderError
from footnote.llm.profiles import get_profile
from footnote.types import Provider, ProviderReason

KEY = "nvapi-TESTKEY-not-real"
URL = "https://integrate.api.nvidia.com/v1/chat/completions"
LOCAL = "http://127.0.0.1:11434/v1/chat/completions"
MSG = [{"role": "user", "content": "Grüße"}]


@pytest.fixture
def s(make_settings):
    return make_settings(env={"NVIDIA_API_KEY": KEY})


def nvidia(s, sleeps=None, **kw):
    return LLMClient(
        get_profile(Provider.NVIDIA, s),
        settings=s,
        sleep=(sleeps.append if sleeps is not None else lambda _: None),
        **kw,
    )


OK = {
    "model": "m",
    "choices": [{"message": {"content": "hi", "reasoning": "because"}}],
    "usage": {"prompt_tokens": 5, "completion_tokens": 2},
}


@respx.mock
def test_200_records_exact_bytes_and_masks(s):
    route = respx.post(URL).respond(200, json=OK)
    r = nvidia(s).chat(MSG, model="nvidia/x", thinking=True)
    sent = route.calls[0].request
    assert r.content == "hi" and r.reasoning == "because"
    assert (r.prompt_tokens, r.completion_tokens) == (5, 2)
    assert r.exchange.body == json.loads(sent.content)
    assert r.exchange.body_sha256 == hashlib.sha256(sent.content).hexdigest()
    assert r.exchange.headers == {"Authorization": "Bearer ****"}
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    b = r.exchange.body
    assert (b["temperature"], b["seed"], b["presence_penalty"], b["stream"]) == (0, 7, 0, False)
    assert b["reasoning_effort"] == s.providers.reasoning_effort_on
    assert b["max_tokens"] == s.providers.nvidia.max_tokens + s.providers.nvidia.thinking_reserve
    assert "Grüße" in sent.content.decode()  # ensure_ascii=False
    assert KEY not in r.exchange.model_dump_json() and KEY not in repr(nvidia(s))


@respx.mock
def test_build_body_is_exactly_what_chat_sends(s):
    rf = {"type": "json_object"}
    route = respx.post(URL).respond(200, json=OK)
    c = nvidia(s)
    c.chat(MSG, model="nvidia/x", thinking=False, response_format=rf, max_tokens=99)
    sent = json.loads(route.calls[0].request.content)
    assert c.build_body(MSG, "nvidia/x", False, rf, 99) == sent
    assert KEY not in json.dumps(sent)


@respx.mock
def test_thinking_off_sends_none_and_response_format(s):
    route = respx.post(URL).respond(200, json=OK)
    nvidia(s).chat(MSG, model="m", response_format={"type": "json_object"})
    body = json.loads(route.calls[0].request.content)
    assert body["reasoning_effort"] == "none" and body["max_tokens"] == 4096
    assert body["response_format"] == {"type": "json_object"}


@respx.mock
def test_410_retired_not_retried(s):
    route = respx.post(URL).respond(410, json={"detail": "gone"})
    with pytest.raises(ProviderError) as e:
        nvidia(s).chat(MSG, model="old")
    assert e.value.reason is ProviderReason.RETIRED and route.call_count == 1
    assert e.value.exchange.status == 410 and e.value.exchange.error_code == "retired"


@respx.mock
def test_401_key_invalid_never_leaks(s, caplog):
    respx.post(URL).respond(401, json={"detail": "bad"})
    with caplog.at_level(logging.DEBUG), pytest.raises(ProviderError) as e:
        nvidia(s).chat(MSG, model="m")
    assert e.value.reason is ProviderReason.KEY_INVALID
    assert (
        KEY not in str(e.value) and KEY not in e.value.exchange.model_dump_json() and KEY not in caplog.text
    )


@respx.mock
def test_429_honours_retry_after_then_throttled(s):
    route = respx.post(URL).respond(429, headers={"Retry-After": "3"})
    sleeps: list[float] = []
    with pytest.raises(ProviderError) as e:
        nvidia(s, sleeps).chat(MSG, model="m")
    assert e.value.reason is ProviderReason.THROTTLED
    assert route.call_count == s.providers.max_attempts and sleeps == [3.0] * (s.providers.max_attempts - 1)


@respx.mock
def test_429_then_success(s):
    respx.post(URL).mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(200, json=OK)]
    )
    r = nvidia(s).chat(MSG, model="m")
    assert r.exchange.attempts == 2


@respx.mock
def test_5xx_retried_max_attempts(s):
    route = respx.post(URL).respond(503)
    with pytest.raises(ProviderError) as e:
        nvidia(s).chat(MSG, model="m")
    assert e.value.reason is ProviderReason.UNAVAILABLE and route.call_count == s.providers.max_attempts


@respx.mock
def test_timeout_is_unavailable(s):
    route = respx.post(URL).mock(side_effect=httpx.ReadTimeout("slow"))
    with pytest.raises(ProviderError) as e:
        nvidia(s).chat(MSG, model="m")
    assert e.value.reason is ProviderReason.UNAVAILABLE and route.call_count == s.providers.max_attempts


@respx.mock
def test_malformed_reply_is_bad_response(s):
    respx.post(URL).respond(200, json={"nope": 1})
    with pytest.raises(ProviderError) as e:
        nvidia(s, max_attempts=1).chat(MSG, model="m")
    assert e.value.exchange.error_code == "bad_response"


@respx.mock
def test_no_key_makes_no_http_call(make_settings):
    s = make_settings()
    route = respx.post(URL).respond(200, json=OK)
    with pytest.raises(ProviderError) as e:
        nvidia(s).chat(MSG, model="m")
    assert e.value.reason is ProviderReason.NO_KEY and route.call_count == 0


@respx.mock
def test_ollama_has_no_auth_header(s):
    route = respx.post(LOCAL).respond(200, json={"model": "q", "choices": [{"message": {"content": "x"}}]})
    r = LLMClient(get_profile(Provider.OLLAMA, s), settings=s).chat(MSG)
    assert "authorization" not in route.calls[0].request.headers and r.exchange.headers == {}
    assert r.exchange.body["model"] == "qwen3.5:9b-16k" and r.exchange.body["max_tokens"] == 2048


@respx.mock
@pytest.mark.parametrize("code", [400, 413, 422])
def test_other_4xx_is_bad_request_and_not_retried(s, code):
    route = respx.post(URL).respond(code, json={"detail": "nope"})
    sleeps: list[float] = []
    with pytest.raises(ProviderError) as e:
        nvidia(s, sleeps).chat(MSG, model="m")
    assert e.value.reason is ProviderReason.BAD_REQUEST and e.value.status == code
    assert route.call_count == 1 and sleeps == []
    assert e.value.exchange.error_code == "bad_request"
