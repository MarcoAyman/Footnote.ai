"""Q1 rewrite: a standalone query for follow-ups (P4-C). Stub: signature fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Sequence

from footnote.llm.fallback import Target
from footnote.retrieve.model import HistoryTurn, RewriteDetail
from footnote.settings import Settings


def rewrite(
    message: str,
    history: Sequence[HistoryTurn],
    *,
    targets: list[Target],
    seq: int | None,
    settings: Settings | None = None,
) -> RewriteDetail:
    """seq None or 1, or no answered turn -> not run (first_turn), query = message. Else one call on the session
    provider's targets with prompts/memory.yaml rewrite_* over the last memory.rewrite_turns answered turns
    (question + rendered answer); {"query": ...} parsed. Any failure -> rewrite_failed, query = message."""
    raise NotImplementedError("P4-C")
