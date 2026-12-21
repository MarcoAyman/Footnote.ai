"""Q4 weighted RRF fusion (P4-A). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from footnote.retrieve.model import ArmResult, ChunkFacts, FusedHit
from footnote.settings import ArmWeights


def fuse(
    arms: Sequence[ArmResult],
    *,
    k: int,
    weights: ArmWeights,
    facts: Callable[[str], ChunkFacts | None],
    limit: int,
) -> list[FusedHit]:
    """score = sum over arms of weight / (k + rank); failed/skipped arms contribute nothing. Leaves with identical
    `text_sha256` are merged only when (law, stand) are equal (both not None): the best-ranked survives, the others
    go to `also_at` and their arm ranks fold into it (best rank per arm). Sorted by (score desc, chunk_id asc),
    ranks 1..n, at most `limit`."""
    raise NotImplementedError("P4-A")
