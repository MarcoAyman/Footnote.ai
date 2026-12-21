"""law_check (P4-A acceptance 2, unit part): held / cited / missing, mixed questions refuse."""

from __future__ import annotations

import uuid

from footnote.retrieve.model import Anchor, LawMention, LawStatus, QueryAnchors, Scope
from footnote.retrieve.scope import law_check
from footnote.types import RefusalReason

SCOPE = Scope(
    library_only=True,
    document_ids=[uuid.UUID(int=1), uuid.UUID(int=2)],
    held_laws=["BGB"],
    cited_laws=["BGB", "USTG"],
)


def mention(abbr: str) -> LawMention:
    return LawMention(abbr=abbr, surface=abbr, start=0, end=len(abbr), via="abbr", after_trigger=False)


def test_no_law_named_no_check():
    assert law_check(QueryAnchors(), SCOPE) == ([], None)
    rn = Anchor(kind="rn", rn="3", label="Rn. 3", start=0, end=5)
    assert law_check(QueryAnchors(anchors=[rn]), SCOPE) == ([], None)


def test_stgb_neither_held_nor_cited_refuses_at_stage_2():
    checks, refusal = law_check(QueryAnchors(laws=[mention("StGB")]), SCOPE)
    assert [(c.abbr, c.status, c.held_by, c.cited_by) for c in checks] == [("STGB", LawStatus.MISSING, 0, 0)]
    assert refusal is not None and refusal.refuse and refusal.stage == 2
    assert refusal.reason == RefusalReason.CODE_LAW_NOT_IN_SCOPE
    assert refusal.codes == ["law_not_in_scope:STGB"]


def test_ustg_cited_only_is_searched():
    checks, refusal = law_check(QueryAnchors(laws=[mention("UStG")]), SCOPE)
    assert [(c.abbr, c.status) for c in checks] == [("USTG", LawStatus.CITED)]
    assert checks[0].held_by == 0 and checks[0].cited_by == 1
    assert refusal is None


def test_bgb_held():
    anchor = Anchor(kind="section", law="BGB", section="573c", label="§ 573c BGB", start=0, end=6)
    checks, refusal = law_check(QueryAnchors(laws=[mention("BGB")], anchors=[anchor]), SCOPE)
    assert [(c.abbr, c.status) for c in checks] == [("BGB", LawStatus.HELD)]  # one check per distinct law
    assert refusal is None


def test_mixed_bgb_and_stgb_refuses():
    checks, refusal = law_check(QueryAnchors(laws=[mention("BGB"), mention("StGB")]), SCOPE)
    assert [(c.abbr, c.status) for c in checks] == [("BGB", LawStatus.HELD), ("STGB", LawStatus.MISSING)]
    assert refusal is not None and refusal.codes == ["law_not_in_scope:STGB"]


def test_anchor_law_alone_is_checked_and_counts_are_used():
    anchor = Anchor(kind="section", law="StGB", section="1", label="§ 1 StGB", start=0, end=3)
    _, refusal = law_check(QueryAnchors(anchors=[anchor]), SCOPE)
    assert refusal is not None and refusal.codes == ["law_not_in_scope:STGB"]
    checks, _ = law_check(QueryAnchors(laws=[mention("BGB")]), SCOPE, counts=({"BGB": 2}, {"BGB": 5}))
    assert (checks[0].held_by, checks[0].cited_by) == (2, 5)
