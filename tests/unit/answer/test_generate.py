"""Q7 generate: parse_answer error codes; generate with repair, the response_format 400 retry and fallback (respx)."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from footnote.answer import prompt as P
from footnote.answer.generate import generate, parse_answer
from footnote.llm.fallback import Target
from footnote.retrieve.model import QueryFailure
from footnote.types import ErrorCode, Provider, ProviderReason

KEY = "nvapi-TESTKEY-not-real"
NV = "https://integrate.api.nvidia.com/v1/chat/completions"
OL = "http://127.0.0.1:11434/v1/chat/completions"
LOCAL = Target(Provider.OLLAMA, "qwen3.5:9b-16k")
CLOUD = Target(Provider.NVIDIA, "nvidia/nemotron-3.5-super-vl-120b-a12b")

GOOD = {
    "status": "answered",
    "language": "de",
    "sentences": [{"text": "Die Kaution beträgt drei Monatsmieten.", "cites": [1]}],
    "citations": [{"n": 1, "source": "S1", "quote": "Die Kaution beträgt drei Monatsmieten und"}],
    "reason": None,
}


def reply(content: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json={"model": "m", "choices": [{"message": {"content": content}}]})


@pytest.fixture
def s(make_settings):
    return make_settings({"providers": {"max_attempts": 1}}, env={"NVIDIA_API_KEY": KEY})


@pytest.fixture
def prompts(s):
    return P.load_prompts(s)


def _build(prompts, *, thinking=False, calls=None):
    def build(t: Target) -> dict:
        if calls is not None:
            calls.append(t)
        return {
            "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "q"}],
            "thinking": thinking,
            "response_format": P.response_format(prompts),
            "max_tokens": 2048,
        }

    return build


def _run(prompts, s, targets, **kw):
    return generate(
        targets,
        _build(prompts, **kw),
        schema=prompts.schema,
        repair_template=prompts.raw["repair"],
        repair_calls=1,
        settings=s,
    )


def _body(call) -> dict:
    return json.loads(call.request.content)


# --- parse_answer --------------------------------------------------------------------------------


def _with(**kw) -> str:
    return json.dumps({**GOOD, **kw}, ensure_ascii=False)


def test_parse_valid_fenced_and_trailing(prompts):
    sch = prompts.schema
    ans, errs = parse_answer(json.dumps(GOOD), sch)
    assert errs == [] and ans is not None and ans.citations[0].source == "S1"
    assert parse_answer("```json\n" + json.dumps(GOOD) + "\n```", sch)[1] == []
    assert parse_answer("```\n" + json.dumps(GOOD) + "\n```", sch)[1] == []
    assert parse_answer(json.dumps(GOOD) + "\n\nHope this helps.", sch)[1] == []
    nc = {
        "status": "not_covered",
        "language": "en",
        "sentences": [],
        "citations": [],
        "reason": "Not in passages.",
    }
    ans, errs = parse_answer(json.dumps(nc), sch)
    assert errs == [] and ans is not None and ans.status == "not_covered"


@pytest.mark.parametrize(
    ("content", "code"),
    [
        ("not json at all", "json_invalid"),
        ('{"status": "answered", ', "json_invalid"),
        ("[1, 2]", "json_invalid"),
        (json.dumps({k: v for k, v in GOOD.items() if k != "reason"}), "missing:reason"),
        (_with(status="maybe"), "enum:status"),
        (_with(language="fr"), "enum:language"),
        (_with(extra=1), "extra:extra"),
        (_with(sentences=[{"text": "x", "cites": [2]}]), "cite_missing:2"),
        (_with(citations=[{"n": 1, "source": "P1", "quote": "abc"}]), "pattern:citations.0.source"),
        (_with(citations=[{"n": 1, "source": "S0", "quote": "abc"}]), "pattern:citations.0.source"),
        (_with(citations=[{"n": 0, "source": "S1", "quote": "abc"}]), "minimum:citations.0.n"),
        (_with(citations=[{"n": "1", "source": "S1", "quote": "abc"}]), "type:citations.0.n"),
        (_with(sentences=[{"text": "", "cites": [1]}]), "min_length:sentences.0.text"),
        (_with(sentences="x"), "type:sentences"),
        (_with(sentences=[{"text": "x", "cites": [1, 1, 1, 1, 1]}]), "max_items:sentences.0.cites"),
        (_with(sentences=[{"text": "x", "cites": []}]), "min_items:sentences.0.cites"),
        (
            _with(citations=[{"n": 1, "source": "S1", "quote": "a"}, {"n": 1, "source": "S2", "quote": "b"}]),
            "duplicate_n:1",
        ),
        (_with(status="not_covered"), "not_covered_with_sentences"),
    ],
)
def test_parse_error_codes(prompts, content, code):
    ans, errs = parse_answer(content, prompts.schema)
    assert ans is None and code in errs


# --- generate ------------------------------------------------------------------------------------


@respx.mock
def test_invalid_json_one_repair_then_ok(prompts, s):
    route = respx.post(OL).mock(side_effect=[reply("Sure! {broken"), reply(json.dumps(GOOD))])
    g = _run(prompts, s, [LOCAL])
    assert g.answer is not None and g.repaired and len(g.chats) == 2 and g.errors == []
    second = _body(route.calls[1])["messages"]
    assert second[-2] == {"role": "assistant", "content": "Sure! {broken"}
    assert second[-1]["role"] == "user" and "json_invalid" in second[-1]["content"]
    assert "response_format" in _body(route.calls[1])


@respx.mock
def test_invalid_twice_gives_none(prompts, s):
    respx.post(OL).mock(side_effect=[reply("{}"), reply("still not it")])
    g = _run(prompts, s, [LOCAL])
    assert g.answer is None and not g.repaired and len(g.chats) == 2
    assert g.errors == ["json_invalid"] and g.raw == "still not it"


@respx.mock
def test_400_on_response_format_retried_without(prompts, s):
    route = respx.post(OL).mock(side_effect=[httpx.Response(400), reply(json.dumps(GOOD))])
    g = _run(prompts, s, [LOCAL])
    assert g.answer is not None and g.format_dropped and g.fallback == []
    assert "response_format" in _body(route.calls[0]) and "response_format" not in _body(route.calls[1])
    assert "response_format" not in g.body


@respx.mock
def test_cloud_503_falls_back_to_local_and_rebuilds(prompts, s):
    respx.post(NV).respond(503)
    respx.post(OL).mock(return_value=reply(json.dumps(GOOD)))
    calls: list[Target] = []
    g = _run(prompts, s, [CLOUD, LOCAL], calls=calls)
    assert calls == [CLOUD, LOCAL]  # build ran again for the local target (its own window)
    assert g.target == LOCAL and g.answer is not None
    [hop] = g.fallback
    assert (hop.from_provider, hop.to_provider, hop.reason) == (
        Provider.NVIDIA,
        Provider.OLLAMA,
        ProviderReason.UNAVAILABLE,
    )


@respx.mock
def test_all_targets_fail_raise_closed_codes(prompts, s):
    respx.post(NV).respond(503)
    respx.post(OL).respond(503)
    with pytest.raises(QueryFailure) as exc:
        _run(prompts, s, [CLOUD, LOCAL])
    assert exc.value.code is ErrorCode.PROVIDER_UNAVAILABLE
    respx.post(NV).respond(410)
    with pytest.raises(QueryFailure) as exc:
        _run(prompts, s, [CLOUD])
    assert exc.value.code is ErrorCode.MODEL_UNAVAILABLE


@respx.mock
def test_repair_call_provider_error_is_schema_failure(prompts, s):
    respx.post(OL).mock(side_effect=[reply("nope"), httpx.Response(503)])
    g = _run(prompts, s, [LOCAL])
    assert g.answer is None and len(g.chats) == 1


@respx.mock
@pytest.mark.parametrize(("thinking", "effort"), [(False, "none"), (True, "high")])
def test_every_body_has_the_frozen_params(prompts, s, thinking, effort):
    nv = respx.post(NV).mock(side_effect=[httpx.Response(400), httpx.Response(503)])
    ol = respx.post(OL).mock(side_effect=[reply("bad"), reply(json.dumps(GOOD))])
    g = _run(prompts, s, [CLOUD, LOCAL], thinking=thinking)
    assert g.answer is not None
    bodies = [_body(c) for c in [*nv.calls, *ol.calls]]
    assert len(bodies) == 4
    for b in bodies:
        assert (b["temperature"], b["seed"], b["presence_penalty"]) == (0, 7, 0)
        assert "top_k" not in b and b["reasoning_effort"] == effort
