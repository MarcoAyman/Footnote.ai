"""Fallback (product) and pins (eval)."""

import json

import httpx
import pytest
import respx

from footnote.llm import fallback, probe
from footnote.llm.client import ProviderError
from footnote.types import Provider, ProviderReason

KEY = "nvapi-TESTSECRET0123456789"
NV = "https://integrate.api.nvidia.com/v1/chat/completions"
OL = "http://127.0.0.1:11434"
OK = {"model": "m", "choices": [{"message": {"content": "x"}}]}
BUILD = lambda t: {"messages": [{"role": "user", "content": "q"}]}


@pytest.fixture(autouse=True)
def clean_cache():
    probe._CACHE.clear()
    probe._CACHE_AT.clear()
    yield
    probe._CACHE.clear()


@pytest.fixture
def s(make_settings):
    return make_settings(env={"NVIDIA_API_KEY": KEY})


def test_ollama_sessions_never_get_cloud(s):
    assert fallback.product_targets(Provider.OLLAMA, s) == [
        fallback.Target(Provider.OLLAMA, "qwen3.5:9b-16k")
    ]


@respx.mock
def test_nvidia_targets_walk_then_local(s):
    _first, second, third = s.providers.nvidia.chat_models
    respx.get(f"{OL}/api/tags").respond(200, json={"models": []})
    respx.post(f"{OL}/api/show").respond(200, json={})
    respx.post(NV).mock(side_effect=[httpx.Response(410), httpx.Response(200, json=OK)])
    t = fallback.product_targets(Provider.NVIDIA, s)
    assert [x.model for x in t] == [second, third, "qwen3.5:9b-16k"] and t[-1].provider is Provider.OLLAMA


@respx.mock
def test_cloud_failure_falls_back_to_local_and_records(s):
    respx.post(NV).respond(429)
    respx.post(f"{OL}/v1/chat/completions").respond(200, json=OK)
    targets = [fallback.Target(Provider.NVIDIA, "n1"), fallback.Target(Provider.OLLAMA, "qwen3.5:9b-16k")]
    res, recs = fallback.run_with_fallback(targets, BUILD, settings=s)
    assert res.exchange.provider is Provider.OLLAMA
    assert (
        len(recs) == 1 and recs[0].reason is ProviderReason.THROTTLED and recs[0].to_model == "qwen3.5:9b-16k"
    )


@respx.mock
def test_local_failure_raises_never_goes_to_cloud(s):
    cloud = respx.post(NV).respond(200, json=OK)
    respx.post(f"{OL}/v1/chat/completions").respond(503)
    with pytest.raises(ProviderError):
        fallback.run_with_fallback(fallback.product_targets(Provider.OLLAMA, s), BUILD, settings=s)
    assert cloud.call_count == 0


def _model_router(codes: dict[str, int]):
    """respx side effect: the status per requested model (200 when not listed)."""

    def route(request: httpx.Request) -> httpx.Response:
        code = codes.get(json.loads(request.content)["model"], 200)
        return httpx.Response(code, json=OK) if code == 200 else httpx.Response(code)

    return route


def _called(route) -> list[tuple[str, int]]:
    return [
        (json.loads(c.request.content)["model"], json.loads(c.request.content)["max_tokens"])
        for c in route.calls
    ]


@respx.mock
def test_eval_pins_cloud_answerer_no_walk(s):
    respx.get(f"{OL}/api/tags").respond(
        200, json={"models": [{"name": "gemma4:12b-it-qat-32k", "digest": "x"}]}
    )
    respx.post(f"{OL}/api/show").respond(200, json={})
    route = respx.post(NV).mock(side_effect=_model_router({}))
    pins = fallback.resolve_eval_pins(Provider.NVIDIA, None, s)
    assert pins.model == s.eval.cloud_answerer and pins.drafter_model == "gemma4:12b-it-qat-32k"
    assert pins.judge_model == "qwen/qwen4-35b-a3b"
    # Exactly one one-token call each for the pinned answerer and the judge it picks: no model walk.
    one = s.probe.full_probe_max_tokens
    assert _called(route) == [(s.eval.cloud_answerer, one), ("qwen/qwen4-35b-a3b", one)]


@respx.mock
def test_eval_judge_candidate_that_does_not_answer_is_not_pinned(s):
    respx.get(f"{OL}/api/tags").respond(
        200, json={"models": [{"name": "gemma4:12b-it-qat-32k", "digest": "x"}]}
    )
    route = respx.post(NV).mock(side_effect=_model_router({"qwen/qwen4-35b-a3b": 410}))
    pins = fallback.resolve_eval_pins(Provider.NVIDIA, None, s)
    assert pins.model == s.eval.cloud_answerer
    assert pins.judge_model is None  # qwen4 is gone; gemma shares the drafter's family
    assert [m for m, _ in _called(route)] == [s.eval.cloud_answerer, "qwen/qwen4-35b-a3b"]


@respx.mock
def test_eval_local_answerer_verifies_its_cloud_judge(s):
    respx.get(f"{OL}/api/tags").respond(200, json={"models": []})
    route = respx.post(NV).mock(side_effect=_model_router({}))
    pins = fallback.resolve_eval_pins(Provider.OLLAMA, None, s)
    assert pins.model == "qwen3.5:9b-16k" and pins.judge_model == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert _called(route) == [("nvidia/nemotron-3.5-super-vl-120b-a12b", s.probe.full_probe_max_tokens)]


def test_eval_cloud_judge_without_key_makes_no_call(make_settings):
    s = make_settings(env={})
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{OL}/api/tags").respond(200, json={"models": []})
        route = mock.post(NV).respond(200, json=OK)
        pins = fallback.resolve_eval_pins(Provider.OLLAMA, None, s)
    assert pins.judge_model is None and route.call_count == 0


@respx.mock
def test_eval_pin_names_the_model_when_it_cannot_answer(s):
    respx.post(NV).respond(410)
    with pytest.raises(ProviderError) as e:
        fallback.resolve_eval_pins(Provider.NVIDIA, None, s)
    assert s.eval.cloud_answerer in str(e.value) and e.value.reason is ProviderReason.RETIRED


@respx.mock
def test_eval_pins_local_judge_none_without_free_family(s):
    respx.get(f"{OL}/api/tags").respond(200, json={"models": []})
    respx.post(NV).respond(429)
    pins = fallback.resolve_eval_pins(Provider.OLLAMA, None, s)
    assert pins.model == "qwen3.5:9b-16k" and pins.judge_model is None


def test_assert_same_pins():
    a = fallback.EvalPins(provider=Provider.OLLAMA, model="m", judge_model="j", drafter_model="d")
    fallback.assert_same_pins(a, a.model_copy())
    with pytest.raises(ValueError, match="judge_model"):
        fallback.assert_same_pins(a, a.model_copy(update={"judge_model": "k"}))
