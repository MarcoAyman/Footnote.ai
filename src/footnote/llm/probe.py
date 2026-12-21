"""Provider probe (plan 7.2): reachability, model presence, digest and one tiny completion, for both providers."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from footnote.llm.client import LLMClient, ProviderError
from footnote.llm.profiles import get_profile
from footnote.settings import Settings, get_settings
from footnote.types import Provider, ProviderReason, ProviderStatus, utc_now_iso

_CACHE: dict[Provider, ProviderStatus] = {}
_CACHE_AT: dict[Provider, float] = {}


def _never(provider: Provider, s: Settings) -> ProviderStatus:
    p = get_profile(provider, s)
    return ProviderStatus(
        provider=provider,
        available=False,
        reason=ProviderReason.UNAVAILABLE,
        chat_model=None,
        context_tokens=p.context_tokens,
        assumed=p.context_assumed,
        probed_at=None,
    )


def cached_status(settings: Settings | None = None) -> dict[Provider, ProviderStatus]:
    """Last probe results; no I/O. Never probed: unavailable with probed_at None."""
    s = settings or get_settings()
    return {p: _CACHE.get(p) or _never(p, s) for p in Provider}


def _status(
    s: Settings,
    provider: Provider,
    available: bool,
    reason: ProviderReason,
    model: str | None,
    *,
    retired: tuple[str, ...] = (),
    full: bool = False,
) -> ProviderStatus:
    p = get_profile(provider, s)
    st = ProviderStatus(
        provider=provider,
        available=available,
        reason=reason,
        chat_model=model,
        context_tokens=p.context_tokens,
        assumed=p.context_assumed,
        retired=retired,
        probed_at=utc_now_iso(),
        full=full,
    )
    _CACHE[provider] = st
    _CACHE_AT[provider] = time.monotonic()
    return st


def _ingest_locked(s: Settings) -> bool:
    return s.resolve(s.probe.ingest_lock_path).exists()


def _paused(provider: Provider, s: Settings) -> ProviderStatus:
    """No probe result yet and probing is paused: unavailable with reason `paused` (not cached)."""
    return _never(provider, s).model_copy(update={"reason": ProviderReason.PAUSED})


# --- Ollama ---------------------------------------------------------------------------------------


def _ollama_tags(s: Settings, http: httpx.Client) -> dict[str, str] | None:
    """{tag: digest} from /api/tags, or None when the daemon is unreachable."""
    try:
        r = http.get(s.providers.ollama.native_url.rstrip("/") + "/api/tags", timeout=5)
        r.raise_for_status()
        return {m["name"]: m.get("digest", "") for m in r.json().get("models", [])}
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def _probe_ollama(s: Settings, full: bool, http: httpx.Client) -> ProviderStatus:
    o = s.providers.ollama
    model = o.chat_model
    tags = _ollama_tags(s, http)
    if tags is None:
        return _status(s, Provider.OLLAMA, False, ProviderReason.UNAVAILABLE, model)
    if model not in tags:
        return _status(s, Provider.OLLAMA, False, ProviderReason.MODEL_MISSING, model)
    try:
        r = http.post(o.native_url.rstrip("/") + "/api/show", json={"model": model}, timeout=10)
        r.raise_for_status()
    except httpx.HTTPError:
        return _status(s, Provider.OLLAMA, False, ProviderReason.UNAVAILABLE, model)
    if o.chat_model_digest and tags[model] != o.chat_model_digest:
        return _status(s, Provider.OLLAMA, False, ProviderReason.DIGEST_MISMATCH, model)
    if not full:
        return _status(s, Provider.OLLAMA, True, ProviderReason.OK, model)
    client = LLMClient(get_profile(Provider.OLLAMA, s), http=http, settings=s, max_attempts=1)
    try:
        client.chat(
            [{"role": "user", "content": "ok"}], model=model, max_tokens=s.probe.full_probe_max_tokens
        )
    except ProviderError as exc:
        return _status(s, Provider.OLLAMA, False, exc.reason, model, full=True)
    reason = ProviderReason.OK
    try:
        ps = http.get(o.native_url.rstrip("/") + "/api/ps", timeout=5).json().get("models", [])
        for m in ps:
            if m.get("name") == model and m.get("size_vram", 0) != m.get("size", 0):
                reason = ProviderReason.PARTIAL_OFFLOAD
    except (httpx.HTTPError, ValueError):
        pass
    return _status(s, Provider.OLLAMA, True, reason, model, full=True)


# --- NVIDIA ---------------------------------------------------------------------------------------


def _probe_nvidia(s: Settings, http: httpx.Client) -> ProviderStatus:
    prof = get_profile(Provider.NVIDIA, s)
    if s.secrets.nvidia_api_key is None or not s.secrets.nvidia_api_key.get_secret_value():
        return _status(s, Provider.NVIDIA, False, ProviderReason.NO_KEY, None, full=True)
    client = LLMClient(prof, http=http, settings=s, max_attempts=1)
    retired: list[str] = []
    refused = False
    for model in prof.chat_models:
        try:
            client.chat(
                [{"role": "user", "content": "ok"}], model=model, max_tokens=s.probe.full_probe_max_tokens
            )
        except ProviderError as exc:
            if exc.reason is ProviderReason.RETIRED:
                retired.append(model)
                continue
            if exc.reason is ProviderReason.BAD_REQUEST:  # this model refuses the request: try the next one
                refused = True
                continue
            return _status(s, Provider.NVIDIA, False, exc.reason, None, retired=tuple(retired), full=True)
        return _status(s, Provider.NVIDIA, True, ProviderReason.OK, model, retired=tuple(retired), full=True)
    last = ProviderReason.BAD_REQUEST if refused else ProviderReason.RETIRED
    return _status(s, Provider.NVIDIA, False, last, None, retired=tuple(retired), full=True)


# --- public ---------------------------------------------------------------------------------------


def _client(s: Settings) -> httpx.Client:
    return httpx.Client(timeout=s.providers.timeout_s)


def probe_light(settings: Settings | None = None) -> dict[Provider, ProviderStatus]:
    """Ollama tags + show only (never loads a model); NVIDIA cached for `probe.nvidia_cache_s`.

    While the ingest lock exists nothing is probed: cached results come back unchanged, and a provider never
    probed yet comes back unavailable with reason `paused`."""
    s = settings or get_settings()
    if _ingest_locked(s):
        return {p: _CACHE.get(p) or _paused(p, s) for p in Provider}
    with _client(s) as http:
        out = {Provider.OLLAMA: _probe_ollama(s, False, http)}
        fresh = (
            Provider.NVIDIA in _CACHE
            and time.monotonic() - _CACHE_AT[Provider.NVIDIA] < s.probe.nvidia_cache_s
        )
        out[Provider.NVIDIA] = _CACHE[Provider.NVIDIA] if fresh else _probe_nvidia(s, http)
    return out


def probe_full(settings: Settings | None = None) -> dict[Provider, ProviderStatus]:
    s = settings or get_settings()
    with _client(s) as http:
        return {Provider.OLLAMA: _probe_ollama(s, True, http), Provider.NVIDIA: _probe_nvidia(s, http)}


def resolve_cli_provider(choice: Any, settings: Settings | None = None) -> Provider:
    """auto = nvidia if the key is set and the probe passes, else ollama (CLI over library documents only)."""
    from footnote.types import ProviderChoice, parse_provider_choice

    s = settings or get_settings()
    c = choice if isinstance(choice, ProviderChoice) else parse_provider_choice(str(choice))
    if c is not ProviderChoice.AUTO:
        return Provider(c.value)
    if s.secrets.nvidia_api_key is None:
        return Provider.OLLAMA
    with _client(s) as http:
        st = _probe_nvidia(s, http)
    return Provider.NVIDIA if st.available else Provider.OLLAMA


def _mask(s: Settings) -> str:
    return "nvapi-…(set)" if s.secrets.nvidia_api_key is not None else "(not set)"


def _line(st: ProviderStatus) -> str:
    flag = "available" if st.available else "UNAVAILABLE"
    ctx = f"{st.context_tokens}{' (assumed)' if st.assumed else ''}"
    retired = f"  retired={','.join(st.retired)}" if st.retired else ""
    return (
        f"{st.provider.value:7} {flag:11} reason={st.reason.value}  model={st.chat_model}  ctx={ctx}{retired}"
    )


def cli_probe(args: Any) -> int:
    """`footnote llm probe`: prints both providers (key masked). Exit 0 even if one is down."""
    s = get_settings()
    which = getattr(args, "provider", "all")
    full = bool(getattr(args, "full", False))
    with _client(s) as http:
        res: dict[Provider, ProviderStatus] = {}
        if which in ("ollama", "all"):
            res[Provider.OLLAMA] = _probe_ollama(s, full, http)
        if which in ("nvidia", "all"):
            res[Provider.NVIDIA] = _probe_nvidia(s, http)
    if getattr(args, "json", False):
        payload = {
            "nvidia_api_key": _mask(s),
            "providers": {p.value: json.loads(st.model_dump_json()) for p, st in res.items()},
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    print(f"NVIDIA_API_KEY: {_mask(s)}")
    for st in res.values():
        print(_line(st))
    return 0
