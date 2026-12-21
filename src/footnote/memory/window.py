"""Window budgets, the pre-call check and the truncation guard (plan 8, Q5-Q7; P4-C). Stub."""

from __future__ import annotations

from footnote.retrieve.model import TokenEstimate, WindowBudget
from footnote.settings import Settings
from footnote.types import Provider


def budget(provider: Provider, *, thinking: bool, settings: Settings | None = None) -> WindowBudget:
    """window = profile context_tokens; room = window - max_tokens - (thinking_reserve if thinking);
    context_budget: ollama 6000 (4000 with thinking), nvidia 12000; line = trigger_override_tokens if set (lowered)
    else ceil(window * trigger_share) (16,384 -> 11,469). Worked numbers: tests/memory/test_window_16k.py (8)."""
    raise NotImplementedError("P4-C")


def fits(estimate: TokenEstimate, budget: WindowBudget) -> bool:
    """estimate.total + output_reserve + thinking_reserve <= window."""
    raise NotImplementedError("P4-C")


def truncation_guard(prompt_tokens: int | None, budget: WindowBudget) -> bool:
    """True (turn failed, window_overflow) when the vendor prompt_tokens exceed room; None -> False."""
    raise NotImplementedError("P4-C")
