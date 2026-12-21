"""Fuse (acceptance 5) and grade (acceptance 6): RRF by hand, the (law, Stand) merge rule, failed arms, ties."""

from __future__ import annotations

import uuid

import pytest

from footnote.retrieve.fuse import fuse
from footnote.retrieve.grade import grade, grade_refusal
from footnote.retrieve.model import ArmHit, ArmName, ArmResult, ChunkFacts, FusedHit, Grade
from footnote.settings import ArmWeights
from footnote.types import RefusalReason, StageStatus

DA, DB, DC = uuid.UUID(int=0xAA << 120), uuid.UUID(int=0xBB << 120), uuid.UUID(int=0xCC << 120)
W = ArmWeights(anchor=1.0, bm25=1.0, dense=1.0)


def cid(doc: uuid.UUID, o: int) -> str:
    return f"{doc.hex[:8]}:{o:05d}"


def arm(name: ArmName, hits: list[tuple[uuid.UUID, int, float]], status=StageStatus.OK) -> ArmResult:
    return ArmResult(
        arm=name,
        status=status,
        ms=0,
        hits=[
            ArmHit(chunk_id=cid(d, o), document_id=d, ordinal=o, rank=i, score=s)
            for i, (d, o, s) in enumerate(hits, start=1)
        ],
    )


def no_facts(_: str) -> ChunkFacts | None:
    return None


def test_rrf_arithmetic_by_hand():
    a = arm(ArmName.ANCHOR, [(DA, 1, 1.0)])
    b = arm(ArmName.BM25, [(DB, 1, 9.0), (DA, 1, 5.0)])
    d = arm(ArmName.DENSE, [(DA, 1, 0.8), (DB, 1, 0.7), (DC, 1, 0.6)])
    w = ArmWeights(anchor=2.0, bm25=0.5, dense=1.0)
    out = fuse([a, b, d], k=60, weights=w, facts=no_facts, limit=50)
    assert [h.chunk_id for h in out] == [cid(DA, 1), cid(DB, 1), cid(DC, 1)]
    assert out[0].score == pytest.approx(2.0 / 61 + 0.5 / 62 + 1.0 / 61)
    assert out[1].score == pytest.approx(0.5 / 61 + 1.0 / 62)
    assert out[2].score == pytest.approx(1.0 / 63)
    assert out[0].ranks == {ArmName.ANCHOR: 1, ArmName.BM25: 2, ArmName.DENSE: 1}
    assert out[0].contributions[ArmName.ANCHOR] == pytest.approx(2.0 / 61)
    assert out[0].cosine == 0.8 and out[2].cosine == 0.6
    assert [h.rank for h in out] == [1, 2, 3]


def test_failed_and_skipped_arms_contribute_nothing():
    b = arm(ArmName.BM25, [(DA, 1, 3.0)])
    bad = arm(ArmName.DENSE, [(DB, 1, 0.9)], status=StageStatus.FAILED)
    skip = ArmResult(arm=ArmName.ANCHOR, status=StageStatus.SKIPPED, ms=0, code="arm_skipped")
    out = fuse([skip, b, bad], k=60, weights=W, facts=no_facts, limit=50)
    assert [h.chunk_id for h in out] == [cid(DA, 1)] and out[0].cosine is None


def test_ties_by_chunk_id_and_limit():
    b = arm(ArmName.BM25, [(DB, 2, 1.0)])
    d = arm(ArmName.DENSE, [(DA, 7, 0.5)])
    out = fuse([b, d], k=60, weights=W, facts=no_facts, limit=50)
    assert out[0].score == out[1].score
    assert [h.chunk_id for h in out] == [cid(DA, 7), cid(DB, 2)]
    assert len(fuse([b, d], k=60, weights=W, facts=no_facts, limit=1)) == 1


def facts_table(table: dict[str, tuple[str | None, str | None, str]]):
    def get(chunk_id: str) -> ChunkFacts | None:
        if chunk_id not in table:
            return None
        law, stand, sha = table[chunk_id]
        doc8, o = chunk_id.split(":")
        return ChunkFacts(
            chunk_id=chunk_id,
            document_id=uuid.UUID(doc8 + "0" * 24),
            ordinal=int(o),
            law=law,
            stand=stand,
            text_sha256=sha,
            anchor_label=f"label {chunk_id}",
        )

    return get


def test_merge_same_text_same_law_and_stand():
    b = arm(ArmName.BM25, [(DA, 1, 2.0), (DB, 1, 1.0)])
    d = arm(ArmName.DENSE, [(DB, 1, 0.9), (DC, 1, 0.8)])
    facts = facts_table(
        {cid(DA, 1): ("BGB", "2025", "x"), cid(DB, 1): ("BGB", "2025", "x"), cid(DC, 1): ("BGB", "2024", "x")}
    )
    out = fuse([b, d], k=60, weights=W, facts=facts, limit=50)
    by = {h.chunk_id: h for h in out}
    assert set(by) == {cid(DB, 1), cid(DC, 1)}  # DA folded into DB (better fused), DC is another Stand
    head = by[cid(DB, 1)]
    assert [x.chunk_id for x in head.also_at] == [cid(DA, 1)]
    assert head.also_at[0].anchor_label == f"label {cid(DA, 1)}"
    assert head.ranks == {ArmName.BM25: 1, ArmName.DENSE: 1}  # best rank per arm folded in
    assert head.score == pytest.approx(1 / 61 + 1 / 61)
    assert by[cid(DC, 1)].also_at == []


def test_no_merge_without_law_or_stand():
    b = arm(ArmName.BM25, [(DA, 1, 2.0), (DB, 1, 1.0)])
    facts = facts_table({cid(DA, 1): (None, None, "x"), cid(DB, 1): (None, None, "x")})
    out = fuse([b], k=60, weights=W, facts=facts, limit=50)
    assert [h.chunk_id for h in out] == [cid(DA, 1), cid(DB, 1)]


def fused(chunk: str, rank: int, *, cos: float | None, anchor: bool = False) -> FusedHit:
    ranks = {ArmName.ANCHOR: 1} if anchor else {}
    if cos is not None:
        ranks[ArmName.DENSE] = rank
    return FusedHit(
        chunk_id=chunk, document_id=DA, ordinal=rank, rank=rank, score=1.0 / rank, ranks=ranks, cosine=cos
    )


@pytest.mark.parametrize(
    ("cosines", "anchor", "want"),
    [
        ([0.62, 0.40], False, Grade.OK),
        ([0.50], False, Grade.OK),
        ([0.49, 0.31], False, Grade.LOW),
        ([0.30], False, Grade.LOW),
        ([0.29, 0.10], False, Grade.NONE),
        ([None], False, Grade.NONE),
        ([0.05], True, Grade.OK),  # anchor shortcut
        ([], False, Grade.NONE),
    ],
)
def test_grade_thresholds(cosines, anchor, want):
    hits = [
        fused(f"aa000000:{i:05d}", i, cos=c, anchor=anchor and i == 1) for i, c in enumerate(cosines, start=1)
    ]
    r = grade(hits, ok_min=0.50, low_min=0.30, top_n=10)
    assert r.grade == want and r.anchor_hit == (anchor and bool(cosines))
    assert (r.ok_min, r.low_min) == (0.50, 0.30)


def test_grade_looks_at_top_n_only():
    hits = [fused(f"aa000000:{i:05d}", i, cos=0.1) for i in range(1, 11)]
    hits.append(fused("aa000000:00011", 11, cos=0.9, anchor=True))
    r = grade(hits, ok_min=0.5, low_min=0.3, top_n=10)
    assert r.grade == Grade.NONE and r.signal == pytest.approx(0.1) and not r.anchor_hit


def test_grade_refusal():
    none = grade([], ok_min=0.5, low_min=0.3, top_n=10)
    dec = grade_refusal(none)
    assert dec is not None and dec.refuse and dec.stage == 4
    assert dec.reason == RefusalReason.CODE_NO_EVIDENCE and dec.codes == ["grade_none"]
    assert (
        grade_refusal(grade([fused("aa000000:00001", 1, cos=0.4)], ok_min=0.5, low_min=0.3, top_n=10)) is None
    )
