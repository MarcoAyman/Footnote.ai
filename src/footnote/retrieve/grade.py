"""Q4 evidence grade (P4-A). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Sequence

from footnote.retrieve.model import FusedHit, GradeResult, RefusalDecision


def grade(fused: Sequence[FusedHit], *, ok_min: float, low_min: float, top_n: int) -> GradeResult:
    """Over the first `top_n` fused hits: anchor-arm hit present -> ok; else signal = best cosine;
    >= ok_min -> ok, >= low_min -> low, else (or no hits) -> none."""
    raise NotImplementedError("P4-A")


def grade_refusal(result: GradeResult) -> RefusalDecision | None:
    """grade none -> RefusalDecision(stage 4, code:no_evidence, codes ["grade_none"]); else None."""
    raise NotImplementedError("P4-A")
