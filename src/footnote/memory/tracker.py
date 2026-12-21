"""Q10 tracker: compact after a complete answer when the projected next request crosses the line (P4-C). Stub."""

from __future__ import annotations

from collections.abc import Sequence

from footnote.retrieve.model import HistoryTurn, Note, TrackerDecision, WindowBudget


def full_turns(history: Sequence[HistoryTurn], notes: Sequence[Note]) -> list[HistoryTurn]:
    """Answered/partial/refused turns without a note, oldest first (failed turns never re-sent)."""
    raise NotImplementedError("P4-C")


def compaction_candidates(
    history: Sequence[HistoryTurn], notes: Sequence[Note], *, keep_last: int
) -> list[int]:
    """Seqs of full turns except the last `keep_last` answered ones (refused counts as complete; failed never)."""
    raise NotImplementedError("P4-C")


def decide(
    *,
    system_tokens: int,
    history: Sequence[HistoryTurn],
    notes: Sequence[Note],
    budget: WindowBudget,
    keep_last: int,
) -> TrackerDecision:
    """projected = system + rendered notes + full turns + budget.context_budget (estimates); compact when
    projected >= budget.line_tokens and there are candidates."""
    raise NotImplementedError("P4-C")
