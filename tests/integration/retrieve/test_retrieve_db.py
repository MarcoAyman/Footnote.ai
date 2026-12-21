"""Retrieve on Postgres (P4-A acceptance 2-8): scope + law check, anchor arm, exact dense arm, BM25 from the
database, select on stored chunks, and the same query twice giving identical stage details."""

from __future__ import annotations

import json
import os
import uuid

import numpy as np
import pytest

from footnote.api.errors import ApiError
from footnote.db.repos import chunks, documents
from footnote.retrieve import anchors as anc
from footnote.retrieve.dense import dense_arm
from footnote.retrieve.fuse import fuse
from footnote.retrieve.grade import grade, grade_refusal
from footnote.retrieve.lexical import Bm25Store
from footnote.retrieve.model import (
    ArmName,
    FiltersDetail,
    FuseDetail,
    LawStatus,
    QueryCode,
    QueryFailure,
    SearchDetail,
    SelectDetail,
)
from footnote.retrieve.scope import law_check, resolve_scope
from footnote.retrieve.select import select
from footnote.types import ErrorCode, StageStatus, chunk_display_id

from .conftest import DIMS, unit


@pytest.fixture
def lex(db_settings):
    return anc.load_lexicon(db_settings)


def cid(doc, o: int) -> str:
    return chunk_display_id(doc.id, o)


# --- scope + law check -----------------------------------------------------------------------------


def test_scope_stateless_and_session(pool, keys, corpus):
    with pool.connection() as conn:
        lib = resolve_scope(conn, session_id=None, document_ids=None, keys=keys)
        assert set(corpus.library_ids) <= set(lib.document_ids) and lib.library_only
        assert (
            corpus.not_ready.id not in lib.document_ids + lib.not_ready_ids
        )  # stateless: ready documents only
        assert corpus.unsearchable.id in lib.unsearchable_ids
        assert corpus.upload.id not in lib.document_ids
        assert lib.document_ids == sorted(lib.document_ids)
        named = resolve_scope(
            conn,
            session_id=None,
            document_ids=[corpus.bgb.id, corpus.not_ready.id, corpus.unsearchable.id],
            keys=keys,
        )
        assert named.document_ids == [corpus.bgb.id]
        assert named.not_ready_ids == [corpus.not_ready.id] and named.unsearchable_ids == [
            corpus.unsearchable.id
        ]
        assert named.held_laws == ["BGB"] and named.cited_laws == []
        with pytest.raises(ApiError) as exc:
            resolve_scope(
                conn, session_id=None, document_ids=[corpus.upload.id], keys=keys
            )  # not a library doc
        assert exc.value.code == ErrorCode.NOT_FOUND
        sess = resolve_scope(conn, session_id=corpus.session_id, document_ids=None, keys=keys)
        assert sess.document_ids == sorted([corpus.bgb.id, corpus.upload.id]) and not sess.library_only
        assert sess.held_laws == ["BGB"] and sess.cited_laws == ["BGB"]
        with pytest.raises(ApiError):
            resolve_scope(conn, session_id=corpus.session_id, document_ids=[corpus.guidance.id], keys=keys)
        with pytest.raises(ApiError):
            resolve_scope(conn, session_id=uuid.uuid4(), document_ids=None, keys=keys)


def test_law_check_end_to_end(pool, keys, corpus, lex):
    ids = [corpus.bgb.id, corpus.bgb_copy.id, corpus.guidance.id]
    with pool.connection() as conn:
        scope = resolve_scope(conn, session_id=None, document_ids=ids, keys=keys)
    assert scope.held_laws == ["BGB"] and scope.cited_laws == ["USTG"]
    checks, refusal = law_check(anc.parse_anchors("Ist Diebstahl nach dem StGB strafbar?", lex), scope)
    assert refusal is not None and refusal.stage == 2 and refusal.codes == ["law_not_in_scope:STGB"]
    checks, refusal = law_check(anc.parse_anchors("Was gilt nach § 14 UStG für Gutschriften?", lex), scope)
    assert refusal is None and [(c.abbr, c.status, c.cited_by) for c in checks] == [
        ("USTG", LawStatus.CITED, 1)
    ]
    checks, refusal = law_check(anc.parse_anchors("§ 573c BGB", lex), scope)
    assert refusal is None and [(c.abbr, c.status, c.held_by) for c in checks] == [("BGB", LawStatus.HELD, 2)]
    _, refusal = law_check(anc.parse_anchors("§ 573c BGB und § 242 StGB", lex), scope)
    assert refusal is not None and refusal.codes == ["law_not_in_scope:STGB"]


# --- anchor arm ------------------------------------------------------------------------------------


def test_anchor_arm(pool, keys, corpus, lex):
    with pool.connection() as conn:
        scope = resolve_scope(conn, session_id=None, document_ids=corpus.library_ids, keys=keys)
        res = anc.anchor_arm(conn, anc.parse_anchors("§ 573c Abs. 2 BGB", lex), scope, keys=keys, top_k=50)
        assert res.status == StageStatus.OK
        want = sorted([cid(corpus.bgb, 2), cid(corpus.bgb_copy, 2), cid(corpus.bgb_old, 2)])
        assert [h.chunk_id for h in res.hits] == want  # Abs. 2 only, ties by chunk_id
        assert {h.score for h in res.hits} == {1.0} and res.hits[0].matched == ["§ 573c Abs. 2 BGB"]
        res = anc.anchor_arm(conn, anc.parse_anchors("Was regelt § 573c?", lex), scope, keys=keys, top_k=50)
        assert {h.score for h in res.hits} == {0.5} and len(
            res.hits
        ) == 6  # law-less: both Absätze, three copies
        res = anc.anchor_arm(conn, anc.parse_anchors("IX ZR 123/22 Rn. 2", lex), scope, keys=keys, top_k=50)
        assert [(h.chunk_id, h.score, h.matched) for h in res.hits] == [
            (cid(corpus.decision, 2), 1.0, ["Az. IX ZR 123/22", "Rn. 2"])
        ]
        res = anc.anchor_arm(conn, anc.parse_anchors("Az. IX ZR 123/22", lex), scope, keys=keys, top_k=50)
        assert [h.chunk_id for h in res.hits] == [cid(corpus.decision, o) for o in corpus.decision.leaves]
        res = anc.anchor_arm(conn, anc.parse_anchors("Rn. 3", lex), scope, keys=keys, top_k=50)
        assert [(h.chunk_id, h.score) for h in res.hits] == [(cid(corpus.decision, 3), 0.5)]
        res = anc.anchor_arm(conn, anc.parse_anchors("Kaution", lex), scope, keys=keys, top_k=50)
        assert res.status == StageStatus.SKIPPED and res.code == QueryCode.ARM_SKIPPED.value
        res = anc.anchor_arm(conn, anc.parse_anchors("§ 573c BGB", lex), scope, keys=keys, top_k=2)
        assert len(res.hits) == 2 and [h.rank for h in res.hits] == [1, 2]


# --- dense arm: SQL top 50 == numpy brute force ----------------------------------------------------


def test_dense_sql_equals_numpy_brute_force(pool, keys):
    from footnote.db.repos.chunks import ChunkIn

    rng = np.random.default_rng(42)
    q = unit(rng)
    q64 = q.astype(np.float64)

    def at_cos(c: float) -> np.ndarray:  # a unit vector with cosine c to q
        u = rng.normal(size=DIMS)
        u -= (u @ q64) * q64
        u /= np.linalg.norm(u)
        return (c * q64 + np.sqrt(1 - c * c) * u).astype(np.float32)

    vecs = [at_cos(c) for c in np.linspace(0.9, 0.6, 47)]
    tie = at_cos(0.5)
    vecs += [tie.copy() for _ in range(6)]  # exact ties straddling rank 50
    vecs += [at_cos(c) for c in np.linspace(0.45, -0.2, 60)]
    ordinals = rng.permutation(len(vecs)) + 1
    text = "x" * (len(vecs) + 1)
    with pool.connection() as conn:
        d = documents.insert_library(conn, keys=keys, file_bytes=os.urandom(32), name="dense.pdf")
        rows = [
            ChunkIn(int(o), "leaf", "prose", text[i : i + 1], 1, 1, i, i + 1, 1, embedding=v)
            for i, (o, v) in enumerate(zip(ordinals, vecs, strict=True))
        ]
        rows.append(ChunkIn(0, "leaf", "prose", "x", 1, 1, 0, 1, 1))  # no embedding: never searched
        chunks.insert_many(conn, dek=keys.dek(d.key_id), document_id=d.id, rows=rows)
        documents.set_metadata(conn, d.id, keys=keys, searchable=True)
        documents.set_status(conn, d.id, "ready")
        scope = resolve_scope(conn, session_id=None, document_ids=[d.id], keys=keys)
        res = dense_arm(conn, q, scope, top_k=50)
        stored = chunks.list_for_document(conn, d.id, keys=keys, with_embedding=True)
    assert res.status == StageStatus.OK and res.searched == len(vecs)
    brute = []
    for r in stored:
        if r.embedding is None:
            continue
        e = r.embedding.astype(np.float64)
        brute.append((float(e @ q64 / (np.linalg.norm(e) * np.linalg.norm(q64))), r.display_id))
    brute.sort(key=lambda t: (-t[0], t[1]))
    assert [h.chunk_id for h in res.hits] == [c for _, c in brute[:50]]
    assert [h.score for h in res.hits] == pytest.approx([s for s, _ in brute[:50]], abs=1e-5)
    tied = [h for h in res.hits if abs(h.score - 0.5) < 1e-4]
    assert len(tied) == 3 and [h.chunk_id for h in tied] == sorted(h.chunk_id for h in tied)


# --- BM25 from the database ------------------------------------------------------------------------


def test_bm25_build_ensure_drop(pool, keys, corpus, db_settings):
    store = Bm25Store()
    with pool.connection() as conn:
        store.build_library(conn, keys=keys, settings=db_settings)
        assert store.build_ms is not None and store.build_ms >= 0
        loaded = set(store.loaded())
        assert set(corpus.library_ids) <= loaded
        assert corpus.unsearchable.id not in loaded and corpus.not_ready.id not in loaded
        assert corpus.upload.id not in loaded
        scope = resolve_scope(conn, session_id=corpus.session_id, document_ids=None, keys=keys)
        res, _ = store.search("Kaution Treuhandkonto", scope, top_k=10)
        assert res.hits == []  # the upload is not loaded yet
        store.ensure_session(conn, corpus.session_id, keys=keys, settings=db_settings)
        res, stems = store.search("Kaution Treuhandkonto", scope, top_k=10)
        assert res.hits[0].chunk_id == cid(corpus.upload, 1) and "treuhandkonto" in stems
        assert store.ensure_scope(conn, scope, keys=keys) == 0  # idempotent
        documents.set_metadata(conn, corpus.upload.id, keys=keys, fingerprint="f2")  # re-ingested
        assert store.ensure_scope(conn, scope, keys=keys) == 1
    f = store.facts(cid(corpus.bgb, 1))
    assert f is not None and (f.law, f.stand, f.anchor_label) == ("BGB", "2025-01-01", "§ 573c Abs. 1 BGB")
    assert store.facts(cid(corpus.bgb_copy, 1)).text_sha256 == f.text_sha256
    store.drop_session(corpus.session_id)
    assert corpus.upload.id not in store.loaded() and corpus.bgb.id in store.loaded()
    assert store.facts(cid(corpus.upload, 1)) is None
    assert "treuhandkonto" not in store._vocab
    texts = [corpus.bgb.text, corpus.guidance.text, corpus.decision.text]
    dump = json.dumps({k: repr(v)[:100000] for k, v in vars(store).items()}, ensure_ascii=False)
    assert not any(t.splitlines()[1][:40] in dump for t in texts)  # no decrypted text after the build


# --- select on stored chunks -----------------------------------------------------------------------


def fused_from(conn, keys, scope, store, query, lex, vec):
    a = anc.anchor_arm(conn, anc.parse_anchors(query, lex), scope, keys=keys, top_k=50)
    b, _ = store.search(query, scope, top_k=50)
    d = dense_arm(conn, vec, scope, top_k=50)
    from footnote.settings import ArmWeights

    return fuse([a, b, d], k=60, weights=ArmWeights(anchor=1, bm25=1, dense=1), facts=store.facts, limit=50)


def test_select_on_stored_chunks(pool, keys, corpus, lex, db_settings):
    from footnote.ingest.tokens import count_tokens

    store = Bm25Store()
    rng = np.random.default_rng(9)
    with pool.connection() as conn:
        store.ensure_documents(conn, corpus.library_ids, keys=keys, settings=db_settings)
        scope = resolve_scope(
            conn, session_id=None, document_ids=[corpus.bgb.id, corpus.guidance.id], keys=keys
        )
        fused = fused_from(conn, keys, scope, store, "§ 573c Abs. 1 BGB Kündigungsfrist", lex, unit(rng))
        assert fused[0].chunk_id == cid(corpus.bgb, 1)
        sel = select(
            conn,
            fused,
            budget_tokens=6000,
            max_passages=12,
            keys=keys,
            count_tokens=lambda t: count_tokens(t, db_settings),
        )
        p1 = sel.passages[0]
        assert p1.level == "parent" and p1.chunk_id == cid(corpus.bgb, 0) and p1.label == "S1"
        assert p1.text == corpus.bgb.text[p1.char_start : p1.char_end]
        assert cid(corpus.bgb, 2) in p1.leaf_ids  # the other Absatz joined the § block
        assert p1.title == "Titel bgb.pdf" and p1.file == "bgb.pdf" and p1.score == 1.0
        assert p1.anchor_section == "573c"
        assert sel.used_tokens <= 6000 and sel.used_tokens == sum(p.tokens for p in sel.passages)
        small = p1.tokens - 1
        sel2 = select(
            conn,
            fused,
            budget_tokens=small,
            max_passages=12,
            keys=keys,
            count_tokens=lambda t: count_tokens(t, db_settings),
        )
        assert sel2.passages[0].level == "leaf" and sel2.passages[0].chunk_id == cid(corpus.bgb, 1)
        assert (
            sel2.passages[0].text == corpus.bgb.text[sel2.passages[0].char_start : sel2.passages[0].char_end]
        )
        with pytest.raises(QueryFailure) as exc:
            select(
                conn,
                fused,
                budget_tokens=5,
                max_passages=12,
                keys=keys,
                count_tokens=lambda t: count_tokens(t, db_settings),
            )
        assert exc.value.code == ErrorCode.WINDOW_OVERFLOW


# --- the same query twice: identical details --------------------------------------------------------


def _strip_ms(obj):
    if isinstance(obj, dict):
        return {k: _strip_ms(v) for k, v in obj.items() if k not in ("ms", "embed_ms")}
    if isinstance(obj, list):
        return [_strip_ms(v) for v in obj]
    return obj


def run_q2_q5(conn, keys, settings, store, lex, query, vec, ids):
    from footnote.ingest.tokens import count_tokens

    r = settings.retrieval
    scope = resolve_scope(conn, session_id=None, document_ids=ids, keys=keys)
    qa = anc.parse_anchors(query, lex)
    checks, refusal = law_check(qa, scope)
    filters = FiltersDetail(anchors=qa, scope=scope, law_checks=checks, refusal=refusal)
    store.ensure_scope(conn, scope, keys=keys, settings=settings)
    a = anc.anchor_arm(conn, qa, scope, keys=keys, top_k=r.top_k_per_arm)
    b, stems = store.search(query, scope, top_k=r.top_k_per_arm)
    d = dense_arm(conn, vec, scope, top_k=r.top_k_per_arm)
    search = SearchDetail(arms=[a, b, d], query_stems=stems)
    fused = fuse([a, b, d], k=r.rrf_k, weights=r.weights, facts=store.facts, limit=r.top_k_per_arm)
    g = grade(fused, ok_min=r.grade_ok_min, low_min=r.grade_low_min, top_n=r.fused_top_k)
    fuse_d = FuseDetail(
        rrf_k=r.rrf_k,
        weights={ArmName(k): v for k, v in r.weights.model_dump().items()},
        fused=fused,
        grade=g,
        refusal=grade_refusal(g),
    )
    sel = select(
        conn,
        fused,
        budget_tokens=6000,
        max_passages=settings.answer.max_passages,
        keys=keys,
        count_tokens=lambda t: count_tokens(t, settings),
    )
    select_d = SelectDetail(
        budget_tokens=6000, used_tokens=sel.used_tokens, passages=sel.passages, skipped=sel.skipped
    )
    return [_strip_ms(x.model_dump(mode="json")) for x in (filters, search, fuse_d, select_d)]


def test_same_query_twice_identical_details(pool, keys, corpus, lex, db_settings):
    from footnote.runs import canonical

    rng = np.random.default_rng(3)
    vec = unit(rng)
    q = "Kündigungsfrist nach § 573c BGB für den Vermieter"
    with pool.connection() as conn:
        one = run_q2_q5(conn, keys, db_settings, Bm25Store(), lex, q, vec, corpus.library_ids)
        two = run_q2_q5(conn, keys, db_settings, Bm25Store(), lex, q, vec, corpus.library_ids)
    assert canonical.canonical_json(one) == canonical.canonical_json(two)
    assert json.dumps(one, sort_keys=True) == json.dumps(two, sort_keys=True)  # exact floats too
    fused = one[2]["fused"]
    assert fused[0]["chunk_id"] in {cid(corpus.bgb, 1), cid(corpus.bgb_old, 1)}
    merged = [h for h in fused if h["also_at"]]
    assert merged and {x["chunk_id"] for h in merged for x in h["also_at"]} & {
        cid(corpus.bgb_copy, 1),
        cid(corpus.bgb, 1),
    }
    stands = {h["chunk_id"] for h in fused}
    assert cid(corpus.bgb_old, 1) in stands  # another Stand is never merged
