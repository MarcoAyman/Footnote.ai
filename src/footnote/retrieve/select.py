"""Q5 select: spend the context budget on blocks [S1]..[Sn] (P4-A). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from footnote.retrieve.model import FusedHit, Passage, SkippedBlock


@dataclass
class Selection:
    passages: list[Passage]
    skipped: list[SkippedBlock] = field(default_factory=list)
    used_tokens: int = 0


def select(
    conn: Any,
    fused: Sequence[FusedHit],
    *,
    budget_tokens: int,
    max_passages: int,
    keys: Any,
    count_tokens: Callable[[str], int],
) -> Selection:
    """Walk fused hits in rank order. Block = the leaf's parent (capped, windowed, <= 900 tokens) when it fits the
    remaining budget, else the leaf; a leaf already inside an earlier block joins it (`same_block`). Block cost =
    count_tokens(passage header + text). Stop at `max_passages`. Labels S1.. in block order. Not even the first
    block fits (leaf included) -> raise QueryFailure(window_overflow). Chunk text is decrypted here (chunks repo)."""
    raise NotImplementedError("P4-A")
