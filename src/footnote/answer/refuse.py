"""Q9 refuse: never answer from general knowledge (P4-B). Stub: signature fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Sequence

from footnote.retrieve.model import ModelAnswer, RefusalDecision, SentenceCheck


def decide(
    *,
    code_refusal: RefusalDecision | None,
    answer: ModelAnswer | None,
    sentences: Sequence[SentenceCheck],
) -> tuple[str, RefusalDecision]:
    """-> (outcome answered|partial|refused, decision). Order: a code refusal (Q2/Q4) wins; model not_covered ->
    refused `model`; no backed sentence -> refused `verify:none_backed`; some cut -> partial; else answered."""
    raise NotImplementedError("P4-B")
