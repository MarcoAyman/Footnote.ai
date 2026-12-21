"""Select (acceptance 7) on fake chunk rows: budget, parent -> leaf fallback, same_block, max_passages, overflow."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from footnote.db.repos.chunks import ChunkRow
from footnote.retrieve import select as sel
from footnote.retrieve.model import FusedHit, QueryCode, QueryFailure
from footnote.types import ErrorCode, chunk_display_id

DOC = uuid.UUID(int=0xD0C << 112)
TEXT = ("w " * 400).strip()  # document text: offsets below slice it


def row(
    ordinal: int, level: str, start: int, end: int, *, parent: int | None = None, tokens: int | None = None
):
    text = TEXT[start:end]
    return ChunkRow(
        document_id=DOC,
        ordinal=ordinal,
        display_id=chunk_display_id(DOC, ordinal),
        level=level,
        parent_ordinal=parent,
        kind="law_para" if level == "leaf" else "law_section",
        text=text,
        trail="Buch › Titel",
        page_start=1,
        page_end=2 if level == "parent" else 1,
        printed_page=None,
        char_start=start,
        char_end=end,
        anchor_law="BGB",
        anchor_section="573c",
        anchor_para=str(ordinal),
        anchor_sentence=None,
        anchor_rn=None,
        anchor_label=f"§ 573c Abs. {ordinal} BGB" if level == "leaf" else "§ 573c BGB",
        ref_laws=(),
        flags=(),
        tokens=tokens if tokens is not None else len(text.split()),
    )


# parent 0 = words 0..59 (chars 0..119), leaves 1..3 inside it; parent 4 big (tokens 2000) with leaf 5; leaf 6 alone
ROWS = {
    0: row(0, "parent", 0, 119),
    1: row(1, "leaf", 0, 39, parent=0),
    2: row(2, "leaf", 40, 79, parent=0),
    3: row(3, "leaf", 80, 119, parent=0),
    4: row(4, "parent", 120, 399, tokens=2000),
    5: row(5, "leaf", 120, 199, parent=4),
    6: row(6, "leaf", 400, 479),
}


@pytest.fixture(autouse=True)
def fake_db(monkeypatch):
    def get_many(conn, refs, *, keys):
        return {(d, o): ROWS[o] for d, o in refs if d == DOC and o in ROWS}

    monkeypatch.setattr(sel.chunks_repo, "get_many", get_many)
    monkeypatch.setattr(
        sel.documents_repo,
        "get",
        lambda conn, did, *, keys: SimpleNamespace(name="lease.pdf", title="Mietvertrag"),
    )


def hits(*ordinals: int) -> list[FusedHit]:
    return [
        FusedHit(chunk_id=chunk_display_id(DOC, o), document_id=DOC, ordinal=o, rank=i, score=1.0 / (60 + i))
        for i, o in enumerate(ordinals, start=1)
    ]


def words(text: str) -> int:
    return len(text.split())


def run(fused, budget=1000, max_passages=12):
    return sel.select(
        None,
        fused,
        budget_tokens=budget,
        max_passages=max_passages,
        keys=None,
        count_tokens=words,
        header_template=sel.DEFAULT_HEADER,
    )


def test_parent_block_and_same_block_joins():
    out = run(hits(2, 1, 6))
    assert [p.label for p in out.passages] == ["S1", "S2"]
    p1, p2 = out.passages
    assert p1.level == "parent" and p1.chunk_id == chunk_display_id(DOC, 0)
    assert p1.leaf_ids == [chunk_display_id(DOC, 2), chunk_display_id(DOC, 1)]
    assert p1.text == ROWS[0].text == TEXT[p1.char_start : p1.char_end]
    assert p1.fused_rank == 1 and p1.title == "Mietvertrag" and p1.file == "lease.pdf"
    assert p1.score == 1.0 and p1.anchor_section == "573c"
    assert p2.level == "leaf" and p2.chunk_id == chunk_display_id(DOC, 6) and p2.fused_rank == 3
    assert p2.score == pytest.approx((1 / 63) / (1 / 61))
    assert [(s.chunk_id, s.code) for s in out.skipped] == [(chunk_display_id(DOC, 1), QueryCode.SAME_BLOCK)]
    assert out.used_tokens == sum(p.tokens for p in out.passages) <= 1000


def test_parent_over_cap_or_budget_falls_back_to_the_leaf():
    out = run(hits(5))  # parent 4 has 2000 tokens > the 900 cap
    assert [(p.level, p.chunk_id) for p in out.passages] == [("leaf", chunk_display_id(DOC, 5))]
    header = len("[S1] Mietvertrag | § 573c BGB | page 1-2".split())
    parent_cost = header + words(ROWS[0].text)
    out = run(hits(1), budget=parent_cost - 1)  # the parent does not fit, the leaf does
    assert [p.level for p in out.passages] == ["leaf"]
    assert [(s.chunk_id, s.code) for s in out.skipped] == [(chunk_display_id(DOC, 0), QueryCode.OVER_BUDGET)]


def test_never_exceeds_the_budget_and_skips_what_does_not_fit():
    out = run(hits(1, 6), budget=70)
    assert out.used_tokens <= 70
    assert [p.chunk_id for p in out.passages] == [chunk_display_id(DOC, 0)]
    assert (chunk_display_id(DOC, 6), QueryCode.OVER_BUDGET) in [(s.chunk_id, s.code) for s in out.skipped]


def test_max_passages():
    out = run(hits(5, 6, 1), max_passages=2)
    assert [p.chunk_id for p in out.passages] == [chunk_display_id(DOC, 5), chunk_display_id(DOC, 6)]


def test_first_leaf_too_big_is_window_overflow():
    with pytest.raises(QueryFailure) as exc:
        run(hits(5, 6), budget=10)
    assert exc.value.code == ErrorCode.WINDOW_OVERFLOW and exc.value.note == QueryCode.WINDOW_OVERFLOW


def test_empty_fused_selects_nothing():
    out = run([])
    assert out.passages == [] and out.used_tokens == 0
