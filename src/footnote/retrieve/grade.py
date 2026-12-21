"""Q4 evidence grade (P4-A).

An anchor-arm hit in the fused top 10 means the user named the passage exactly: ok. Otherwise the signal is the best
dense cosine among the fused top 10, compared with `retrieval.grade_ok_min` / `grade_low_min`. Grade none is a code
refusal (`code:no_evidence`) before any model call.
"""

from __future__ import annotations

from collections.abc import Sequence

from footnote.retrieve.model import ArmName, FusedHit, Grade, GradeResult, QueryCode, RefusalDecision
from footnote.types import RefusalReason


def grade(fused: Sequence[FusedHit], *, ok_min: float, low_min: float, top_n: int) -> GradeResult:
    """Over the first `top_n` fused hits: anchor-arm hit present -> ok; else signal = best cosine;
    >= ok_min -> ok, >= low_min -> low, else (or no hits) -> none."""
    top = list(fused[:top_n])
    anchor_hit = any(ArmName.ANCHOR in h.ranks for h in top)
    cosines = [h.cosine for h in top if h.cosine is not None]
    signal = max(cosines) if cosines else None
    if anchor_hit:
        g = Grade.OK
    elif signal is None:
        g = Grade.NONE
    elif signal >= ok_min:
        g = Grade.OK
    elif signal >= low_min:
        g = Grade.LOW
    else:
        g = Grade.NONE
    return GradeResult(grade=g, signal=signal, anchor_hit=anchor_hit, ok_min=ok_min, low_min=low_min)


def grade_refusal(result: GradeResult) -> RefusalDecision | None:
    """grade none -> RefusalDecision(stage 4, code:no_evidence, codes ["grade_none"]); else None."""
    if result.grade != Grade.NONE:
        return None
    return RefusalDecision(
        refuse=True, reason=RefusalReason.CODE_NO_EVIDENCE, stage=4, codes=[QueryCode.GRADE_NONE.value]
    )
