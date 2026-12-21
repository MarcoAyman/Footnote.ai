"""Q9 refuse: never answer from general knowledge (P4-B)."""

from __future__ import annotations

from collections.abc import Sequence

from footnote.retrieve.model import ModelAnswer, QueryCode, RefusalDecision, SentenceCheck
from footnote.types import RefusalReason


def decide(
    *,
    code_refusal: RefusalDecision | None,
    answer: ModelAnswer | None,
    sentences: Sequence[SentenceCheck],
) -> tuple[str, RefusalDecision]:
    """-> (outcome answered|partial|refused, decision). Order: a code refusal (Q2/Q4) wins; model not_covered ->
    refused `model`; no backed sentence -> refused `verify:none_backed`; some cut -> partial; else answered.

    "Some cut" is sentence level: a sentence whose citations were all cut moves to "not from your documents".
    `answer` None (no reply to judge) never answers: it is refused like a reply with no backed sentence."""
    if code_refusal is not None and code_refusal.refuse:
        return "refused", code_refusal
    if answer is not None and answer.status == "not_covered":
        return "refused", RefusalDecision(
            refuse=True, reason=RefusalReason.MODEL, stage=9, codes=[QueryCode.NOT_COVERED.value]
        )
    backed = sum(s.backed for s in sentences)
    if answer is None or backed == 0:
        return "refused", RefusalDecision(
            refuse=True, reason=RefusalReason.VERIFY_NONE_BACKED, stage=8, codes=[QueryCode.NONE_BACKED.value]
        )
    if backed < len(sentences):
        return "partial", RefusalDecision(refuse=False, stage=9)
    return "answered", RefusalDecision(refuse=False, stage=9)
