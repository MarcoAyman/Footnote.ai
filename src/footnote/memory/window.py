"""Window budgets, the pre-call check and the truncation guard (plan 8, Q5-Q7)."""

from __future__ import annotations

import math

from footnote.llm.profiles import get_profile
from footnote.retrieve.model import TokenEstimate, WindowBudget
from footnote.settings import Settings, get_settings
from footnote.types import Provider


def budget(provider: Provider, *, thinking: bool, settings: Settings | None = None) -> WindowBudget:
    """window = profile context_tokens; room = window - max_tokens - (thinking_reserve if thinking);
    context_budget: ollama 6000 (4000 with thinking), nvidia 12000; line = trigger_override_tokens if set (lowered)
    else ceil(window * trigger_share) (16,384 -> 11,469)."""
    s = settings or get_settings()
    prof = get_profile(Provider(provider), s)
    window = prof.context_tokens
    reserve = prof.thinking_reserve if thinking else 0
    cb = s.memory.context_budget_tokens
    if Provider(provider) is Provider.OLLAMA:
        context = cb.local_thinking if thinking else cb.local
    else:
        context = cb.cloud
    override = s.memory.trigger_override_tokens
    lowered = override is not None
    line = override if lowered else math.ceil(round(window * s.memory.trigger_share, 6))
    return WindowBudget(
        provider=Provider(provider),
        window=window,
        output_reserve=prof.max_tokens,
        thinking_reserve=reserve,
        room=window - prof.max_tokens - reserve,
        context_budget=context,
        line_tokens=line,
        line_share=round(line / window, 6) if lowered else s.memory.trigger_share,
        lowered=lowered,
    )


def fits(estimate: TokenEstimate, budget: WindowBudget) -> bool:
    """estimate.total + output_reserve + thinking_reserve <= window."""
    return estimate.total + budget.output_reserve + budget.thinking_reserve <= budget.window


def truncation_guard(prompt_tokens: int | None, budget: WindowBudget) -> bool:
    """True (turn failed, window_overflow) when the vendor prompt_tokens exceed room; None -> False."""
    return prompt_tokens is not None and prompt_tokens > budget.room


def request_max_tokens(budget: WindowBudget) -> int:
    """`max_tokens` for the answer request: thinking tokens count against it, so the thinking reserve is added
    (0 when thinking is off). `fits` already keeps both reserves free in the window."""
    return budget.output_reserve + budget.thinking_reserve
