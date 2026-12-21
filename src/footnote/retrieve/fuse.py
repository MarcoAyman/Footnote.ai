"""Q4 weighted RRF fusion (P4-A).

score(leaf) = sum over arms of weight / (k + rank), summed in the fixed arm order anchor, bm25, dense. The same text
in two places (a statute shipped twice, a guidance quoting a law) is one hit only when both copies are the same law
in the same Stand: the best-ranked copy survives and lists the others in `also_at`.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from footnote.retrieve.model import AlsoAt, ArmName, ArmResult, ChunkFacts, FusedHit
from footnote.settings import ArmWeights
from footnote.types import StageStatus

ARM_ORDER = (ArmName.ANCHOR, ArmName.BM25, ArmName.DENSE)


@dataclass
class _Acc:
    chunk_id: str
    document_id: uuid.UUID
    ordinal: int
    ranks: dict[ArmName, int] = field(default_factory=dict)
    cosine: float | None = None

    def score(self, k: int, weights: ArmWeights) -> tuple[float, dict[ArmName, float]]:
        contrib = {a: getattr(weights, a.value) / (k + self.ranks[a]) for a in ARM_ORDER if a in self.ranks}
        total = 0.0
        for a in ARM_ORDER:
            if a in contrib:
                total += contrib[a]
        return total, contrib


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
    acc: dict[str, _Acc] = {}
    for arm in arms:
        if arm.status != StageStatus.OK:
            continue
        for h in arm.hits:
            a = acc.get(h.chunk_id)
            if a is None:
                a = acc[h.chunk_id] = _Acc(h.chunk_id, h.document_id, h.ordinal)
            if arm.arm not in a.ranks or h.rank < a.ranks[arm.arm]:
                a.ranks[arm.arm] = h.rank
                if arm.arm == ArmName.DENSE:
                    a.cosine = h.score

    def key(x: _Acc) -> tuple[float, str]:
        return (-x.score(k, weights)[0], x.chunk_id)

    groups: dict[tuple[str, str, str], list[_Acc]] = {}
    singles: list[_Acc] = []
    for a in acc.values():
        f = facts(a.chunk_id)
        if f is not None and f.law is not None and f.stand is not None:
            groups.setdefault((f.text_sha256, f.law, f.stand), []).append(a)
        else:
            singles.append(a)
    merged: list[tuple[_Acc, list[_Acc]]] = [(a, []) for a in singles]
    for members in groups.values():
        members.sort(key=key)
        head, rest = members[0], members[1:]
        for other in rest:
            for arm_name, r in other.ranks.items():
                if arm_name not in head.ranks or r < head.ranks[arm_name]:
                    head.ranks[arm_name] = r
                    if arm_name == ArmName.DENSE:
                        head.cosine = other.cosine
        merged.append((head, rest))
    scored = []
    for head, rest in merged:
        total, contrib = head.score(k, weights)
        scored.append((total, head, contrib, rest))
    scored.sort(key=lambda t: (-t[0], t[1].chunk_id))
    out: list[FusedHit] = []
    for rank, (total, head, contrib, rest) in enumerate(scored[:limit], start=1):
        out.append(
            FusedHit(
                chunk_id=head.chunk_id,
                document_id=head.document_id,
                ordinal=head.ordinal,
                rank=rank,
                score=total,
                ranks={a: head.ranks[a] for a in ARM_ORDER if a in head.ranks},
                contributions=contrib,
                cosine=head.cosine,
                also_at=[
                    AlsoAt(
                        chunk_id=o.chunk_id,
                        document_id=o.document_id,
                        anchor_label=(facts(o.chunk_id) or _NO_FACTS).anchor_label,
                    )
                    for o in rest
                ],
            )
        )
    return out


_NO_FACTS = ChunkFacts(
    chunk_id="",
    document_id=uuid.UUID(int=0),
    ordinal=0,
    law=None,
    stand=None,
    text_sha256="",
    anchor_label=None,
)
