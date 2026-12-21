"""Fallback for product use and pins for eval (plan 7.1, 7.3, D12). Cloud falls back to local, never the reverse."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel

from footnote.llm.client import ChatResult, LLMClient, ProviderError
from footnote.llm.probe import _ollama_tags, probe_light
from footnote.llm.profiles import family_of, get_profile, pick_judge
from footnote.settings import Settings, get_settings
from footnote.types import Provider, ProviderReason


@dataclass(frozen=True)
class Target:
    provider: Provider
    model: str


class FallbackRecord(BaseModel):
    from_provider: Provider
    from_model: str
    to_provider: Provider
    to_model: str
    reason: ProviderReason


def product_targets(session_provider: Provider, settings: Settings | None = None) -> list[Target]:
    """nvidia: probe-picked model, the rest of the walk, then local. ollama: local only, never cloud."""
    s = settings or get_settings()
    local = Target(Provider.OLLAMA, s.providers.ollama.chat_model)
    if Provider(session_provider) is Provider.OLLAMA:
        return [local]
    st = probe_light(s)[Provider.NVIDIA]
    walk = [m for m in s.providers.nvidia.chat_models if m not in st.retired]
    if st.chat_model in walk:
        walk.remove(st.chat_model)
        walk.insert(0, st.chat_model)
    return [Target(Provider.NVIDIA, m) for m in walk] + [local]


def run_with_fallback(
    targets: list[Target],
    build: Callable[[Target], dict[str, Any]],
    *,
    settings: Settings | None = None,
) -> tuple[ChatResult, list[FallbackRecord]]:
    """Try targets in order; every ProviderError moves to the next. Raises the last error when all fail."""
    s = settings or get_settings()
    records: list[FallbackRecord] = []
    last: ProviderError | None = None
    for i, t in enumerate(targets):
        client = LLMClient(get_profile(t.provider, s), settings=s)
        try:
            return client.chat(model=t.model, **build(t)), records
        except ProviderError as exc:
            last = exc
            if i + 1 < len(targets):
                nxt = targets[i + 1]
                records.append(
                    FallbackRecord(
                        from_provider=t.provider,
                        from_model=t.model,
                        to_provider=nxt.provider,
                        to_model=nxt.model,
                        reason=exc.reason,
                    )
                )
    if last is None:
        raise ProviderError(ProviderReason.UNAVAILABLE, "no targets")
    raise last


class EvalPins(BaseModel):
    provider: Provider
    model: str
    judge_model: str | None
    drafter_model: str | None


def _cloud_model(s: Settings, model: str) -> bool:
    return model in s.providers.nvidia.chat_models or model == s.eval.cloud_answerer


def _answers(s: Settings, model: str) -> bool:
    """One one-token call to an NVIDIA model, no retries and no walk. No key: False without a call."""
    try:
        LLMClient(get_profile(Provider.NVIDIA, s), settings=s, max_attempts=1).chat(
            [{"role": "user", "content": "ok"}], model=model, max_tokens=s.probe.full_probe_max_tokens
        )
    except ProviderError:
        return False
    return True


def _available(s: Settings, verified: set[str] | None = None) -> Callable[[str], bool]:
    """Availability for judge candidates: local tags for local models; an NVIDIA model must answer a one-token
    call itself before it can be pinned (the probe only shows that the first model of the walk answers).
    `verified` holds models that already answered (the pinned answerer). Results are memoised per resolve."""
    with httpx.Client() as http:
        tags = _ollama_tags(s, http) or {}
    seen: dict[str, bool] = dict.fromkeys(verified or (), True)

    def ok(model: str) -> bool:
        if not _cloud_model(s, model):
            return model in tags
        if model not in seen:
            seen[model] = _answers(s, model)
        return seen[model]

    return ok


def resolve_eval_pins(
    provider: Provider, drafter_model: str | None, settings: Settings | None = None
) -> EvalPins:
    """Fallback off, model walk off. Cloud: `eval.cloud_answerer` must answer, else ProviderError naming it."""
    s = settings or get_settings()
    provider = Provider(provider)
    verified: set[str] = set()
    if provider is Provider.NVIDIA:
        model = s.eval.cloud_answerer
        try:
            LLMClient(get_profile(provider, s), settings=s, max_attempts=1).chat(
                [{"role": "user", "content": "ok"}], model=model, max_tokens=s.probe.full_probe_max_tokens
            )
        except ProviderError as exc:
            raise ProviderError(exc.reason, f"pinned cloud answerer {model}", status=exc.status) from exc
        verified.add(model)
    else:
        model = s.providers.ollama.chat_model
    drafter = drafter_model or s.eval.drafter_fallback
    judge = pick_judge(model, drafter, _available(s, verified), s)
    return EvalPins(provider=provider, model=model, judge_model=judge, drafter_model=drafter)


def assert_same_pins(a: EvalPins, b: EvalPins) -> None:
    """Repro runs 2 and 3 abort on any difference."""
    diff = [f for f in EvalPins.model_fields if getattr(a, f) != getattr(b, f)]
    if diff:
        raise ValueError(
            "eval pins differ: " + ", ".join(f"{f}: {getattr(a, f)!r} != {getattr(b, f)!r}" for f in diff)
        )


__all__ = [
    "EvalPins",
    "FallbackRecord",
    "Target",
    "assert_same_pins",
    "family_of",
    "product_targets",
    "resolve_eval_pins",
    "run_with_fallback",
]
