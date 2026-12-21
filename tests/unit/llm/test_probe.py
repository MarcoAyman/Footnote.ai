"""Probe against mocked Ollama + NVIDIA (7.2); the key never appears in output."""

import json
from types import SimpleNamespace

import httpx
import pytest
import respx

from footnote.llm import probe
from footnote.types import Provider, ProviderReason

KEY = "nvapi-TESTSECRET0123456789"
NV = "https://integrate.api.nvidia.com/v1/chat/completions"
OL = "http://127.0.0.1:11434"
OK = {"model": "m", "choices": [{"message": {"content": "x"}}]}


@pytest.fixture(autouse=True)
def clean_cache():
    probe._CACHE.clear()
    probe._CACHE_AT.clear()
    yield
    probe._CACHE.clear()
    probe._CACHE_AT.clear()


@pytest.fixture
def s(make_settings):
    # Unit tests must not depend on the digest pinned in config/settings.yaml.
    return make_settings(
        env={"NVIDIA_API_KEY": KEY}, overrides={"providers": {"ollama": {"chat_model_digest": None}}}
    )


def tags(digest="d1", name="qwen3.5:9b-16k"):
    respx.get(f"{OL}/api/tags").respond(200, json={"models": [{"name": name, "digest": digest}]})
    respx.post(f"{OL}/api/show").respond(200, json={"details": {}})


@respx.mock
def test_light_ollama_ok_never_chats(s):
    tags()
    chat = respx.post(f"{OL}/v1/chat/completions").respond(200, json=OK)
    respx.post(NV).respond(200, json=OK)
    r = probe.probe_light(s)
    assert r[Provider.OLLAMA].available and not r[Provider.OLLAMA].full and chat.call_count == 0
    assert r[Provider.NVIDIA].chat_model == s.providers.nvidia.chat_models[0]


@respx.mock
def test_missing_model_and_digest_mismatch(make_settings):
    s = make_settings(env={}, overrides={"providers": {"ollama": {"chat_model_digest": "want"}}})
    respx.get(f"{OL}/api/tags").respond(200, json={"models": []})
    assert probe._probe_ollama(s, False, httpx.Client()).reason is ProviderReason.MODEL_MISSING
    tags(digest="other")
    assert probe._probe_ollama(s, False, httpx.Client()).reason is ProviderReason.DIGEST_MISMATCH


@respx.mock
def test_ollama_down(s):
    respx.get(f"{OL}/api/tags").mock(side_effect=httpx.ConnectError("x"))
    st = probe._probe_ollama(s, False, httpx.Client())
    assert not st.available and st.reason is ProviderReason.UNAVAILABLE


@respx.mock
def test_full_partial_offload(s):
    tags()
    respx.post(f"{OL}/v1/chat/completions").respond(200, json=OK)
    respx.get(f"{OL}/api/ps").respond(
        200, json={"models": [{"name": "qwen3.5:9b-16k", "size": 10, "size_vram": 6}]}
    )
    st = probe._probe_ollama(s, True, httpx.Client())
    assert st.available and st.full and st.reason is ProviderReason.PARTIAL_OFFLOAD


@respx.mock
def test_nvidia_walk_skips_retired(s):
    a, b, _ = s.providers.nvidia.chat_models
    route = respx.post(NV).mock(side_effect=[httpx.Response(410), httpx.Response(200, json=OK)])
    st = probe._probe_nvidia(s, httpx.Client())
    assert st.available and st.chat_model == b and st.retired == (a,) and route.call_count == 2


@respx.mock
@pytest.mark.parametrize(
    ("code", "reason"),
    [(401, ProviderReason.KEY_INVALID), (429, ProviderReason.THROTTLED), (503, ProviderReason.UNAVAILABLE)],
)
def test_nvidia_stops_on_non_retired(s, code, reason):
    route = respx.post(NV).respond(code)
    st = probe._probe_nvidia(s, httpx.Client())
    assert not st.available and st.reason is reason and route.call_count == 1


@respx.mock
def test_nvidia_all_retired(s):
    respx.post(NV).respond(404)
    st = probe._probe_nvidia(s, httpx.Client())
    assert st.reason is ProviderReason.RETIRED and len(st.retired) == 3


@respx.mock
def test_nvidia_no_key_makes_no_call(make_settings):
    route = respx.post(NV).respond(200, json=OK)
    st = probe._probe_nvidia(make_settings(env={}), httpx.Client())
    assert st.reason is ProviderReason.NO_KEY and route.call_count == 0


@respx.mock
def test_light_caches_nvidia(s):
    tags()
    route = respx.post(NV).respond(200, json=OK)
    probe.probe_light(s)
    probe.probe_light(s)
    assert route.call_count == 1


def test_cached_status_never_probed(s):
    st = probe.cached_status(s)
    assert all(not v.available and v.probed_at is None for v in st.values())


@respx.mock
def test_resolve_auto(s, make_settings):
    respx.post(NV).respond(200, json=OK)
    assert probe.resolve_cli_provider("auto", s) is Provider.NVIDIA
    assert probe.resolve_cli_provider("local", s) is Provider.OLLAMA
    respx.post(NV).respond(429)
    assert probe.resolve_cli_provider("auto", s) is Provider.OLLAMA
    assert probe.resolve_cli_provider("auto", make_settings(env={})) is Provider.OLLAMA


@respx.mock
def test_cli_output_masks_key(s, capsys):
    tags()
    respx.post(NV).respond(200, json=OK)
    assert probe.cli_probe(SimpleNamespace(provider="all", full=False, json=False)) == 0
    out = capsys.readouterr().out
    assert "nvapi-…(set)" in out and KEY not in out and "ollama" in out and "nvidia" in out
    assert probe.cli_probe(SimpleNamespace(provider="all", full=False, json=True)) == 0
    js = capsys.readouterr().out
    assert KEY not in js and json.loads(js)["providers"]["nvidia"]["available"] is True


@respx.mock
def test_cli_exit_zero_when_down(s, capsys):
    respx.get(f"{OL}/api/tags").mock(side_effect=httpx.ConnectError("x"))
    respx.post(NV).respond(401)
    assert probe.cli_probe(SimpleNamespace(provider="all", full=False, json=False)) == 0
    assert "key_invalid" in capsys.readouterr().out


@respx.mock
def test_nvidia_walk_continues_past_bad_request(s):
    _first, b, _ = s.providers.nvidia.chat_models
    route = respx.post(NV).mock(side_effect=[httpx.Response(400), httpx.Response(200, json=OK)])
    st = probe._probe_nvidia(s, httpx.Client())
    assert st.available and st.chat_model == b and st.retired == () and route.call_count == 2


@respx.mock
def test_nvidia_all_bad_request(s):
    route = respx.post(NV).respond(422)
    st = probe._probe_nvidia(s, httpx.Client())
    assert not st.available and st.reason is ProviderReason.BAD_REQUEST and st.retired == ()
    assert route.call_count == len(s.providers.nvidia.chat_models)


@pytest.fixture
def locked(make_settings, tmp_path):
    lock = tmp_path / ".ingest.lock"
    lock.write_text("ingest")
    return make_settings(
        env={"NVIDIA_API_KEY": KEY},
        overrides={
            "providers": {"ollama": {"chat_model_digest": None}},
            "probe": {"ingest_lock_path": str(lock)},
        },
    )


@respx.mock
def test_light_probe_never_probes_during_ingest_even_with_empty_cache(locked):
    ol_tags = respx.get(f"{OL}/api/tags").respond(200, json={"models": []})
    nv = respx.post(NV).respond(200, json=OK)
    r = probe.probe_light(locked)
    assert ol_tags.call_count == 0 and nv.call_count == 0
    assert all(not st.available and st.reason is ProviderReason.PAUSED for st in r.values())
    assert all(st.probed_at is None for st in r.values())
    assert probe._CACHE == {}  # a pause is not a probe result


@respx.mock
def test_light_probe_returns_cached_unchanged_during_ingest(locked):
    tags()
    respx.post(NV).respond(200, json=OK)
    first = probe.probe_light(locked.model_copy(update={"probe": locked.probe.model_copy(
        update={"ingest_lock_path": "does/not/exist.lock"})}))  # fmt: skip
    calls = len(respx.calls)
    again = probe.probe_light(locked)
    assert again == first and len(respx.calls) == calls
