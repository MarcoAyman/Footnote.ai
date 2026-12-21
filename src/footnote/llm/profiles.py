"""Provider profiles and the model-family rule (plan 7.1, 7.4)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from footnote.settings import Settings, get_settings
from footnote.types import Provider


@dataclass(frozen=True)
class Profile:
    """What the client needs to know about one provider. Never holds the API key."""

    provider: Provider
    base_url: str
    chat_models: tuple[str, ...]  # ollama: (chat_model,); nvidia: the ordered walk list
    context_tokens: int
    context_assumed: bool
    max_tokens: int  # output reserve
    thinking_reserve: int

    def masked_headers(self) -> dict[str, str]:
        """Headers as they are recorded: the key is always `****`."""
        if self.provider is Provider.NVIDIA:
            return {"Authorization": "Bearer ****"}
        return {}


def get_profile(provider: Provider, settings: Settings | None = None) -> Profile:
    s = settings or get_settings()
    if Provider(provider) is Provider.OLLAMA:
        o = s.providers.ollama
        return Profile(
            Provider.OLLAMA,
            o.base_url,
            (o.chat_model,),
            o.context_tokens,
            o.context_assumed,
            o.max_tokens,
            o.thinking_reserve,
        )
    n = s.providers.nvidia
    return Profile(
        Provider.NVIDIA,
        n.base_url,
        tuple(n.chat_models),
        n.context_tokens,
        n.context_assumed,
        n.max_tokens,
        n.thinking_reserve,
    )


def family_of(model: str, settings: Settings | None = None) -> str | None:
    """Family of a model name: the longest matching prefix in `settings.families`, else None."""
    s = settings or get_settings()
    best: str | None = None
    best_len = -1
    for prefix, family in s.families.items():
        if model.startswith(prefix) and len(prefix) > best_len:
            best, best_len = family, len(prefix)
    return best


def pick_judge(
    answerer: str,
    drafter: str,
    available: Callable[[str], bool],
    settings: Settings | None = None,
) -> str | None:
    """First judge candidate whose family differs from BOTH answerer and drafter and is available (7.4).

    A candidate (or a role model) of unknown family cannot be shown to differ, so it never qualifies.
    """
    s = settings or get_settings()
    used = {family_of(answerer, s), family_of(drafter, s)}
    if None in used:
        return None
    for cand in s.eval.judge_candidates:
        fam = family_of(cand, s)
        if fam is not None and fam not in used and available(cand):
            return cand
    return None
