"""Retrieve over the synthetic lease (data/samples) after the real ingest stages, stored in the throwaway database.

Embeddings come from the local embedder when Ollama serves it (else the dense checks are skipped). Checks: the law
check against what the lease really cites, BM25 / anchor / dense hits on its real chunks, select blocks that are exact
slices of the document text, and the same query twice giving identical details.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from footnote.retrieve import anchors as anc
from footnote.retrieve.dense import dense_search
from footnote.retrieve.fuse import fuse
from footnote.retrieve.grade import grade
from footnote.retrieve.lexical import Bm25Store
from footnote.retrieve.model import LawStatus
from footnote.retrieve.scope import law_check, resolve_scope
from footnote.retrieve.select import select
from footnote.types import StageStatus

ROOT = Path(__file__).resolve().parents[3]
LEASE = ROOT / "data" / "samples" / "Mietvertrag_Mueller.pdf"


def _embedder_up(settings) -> bool:
    import httpx

    from footnote.ingest.embed import check_digest

    try:
        with httpx.Client(base_url=settings.providers.ollama.native_url, timeout=3) as http:
            check_digest(settings, http)
        return True
    except Exception:  # noqa: BLE001 - any failure means: no embedder here
        return False


@pytest.fixture
def lease(db_settings, tmp_path, pool):
    """(document id, document text, embedded?) of the lease after triage .. store."""
    from footnote.ingest import model as m
    from footnote.ingest import pipeline as p
    from footnote.ingest.tmp import shm_workdir

    if not LEASE.is_file():
        pytest.skip("data/samples lease missing")
    embedded = _embedder_up(db_settings)
    if not embedded:
        # Without vectors the store marks a document `searchable = false`, so it never enters a scope.
        pytest.skip("needs the Ollama embedder (qwen3-embedding:0.6b) on this machine")
    doc = p.adhoc_doc(LEASE, db_settings)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    sink = p.FileSink(run_dir, doc.source, db_settings)
    with shm_workdir("retrieve-it") as wd:
        ctx = m.DocContext(
            source=doc.source,
            pdf=doc.path.read_bytes(),
            pdf_path=doc.path,
            workdir=wd,
            settings=db_settings,
            job="retrieve-it",
            run_dir=run_dir,
        )
        out = p.run_document(ctx, sink, config="retrieve-it", until="store" if embedded else "metadata")
        assert out.status != "failed", f"{out.failed_stage}:{out.error_code}"
        tree = sink._read(m.STAGE_BY_NAME["tree"])
        if not embedded:  # store without vectors: lexical + anchor arms only
            from footnote.ingest import store
            from footnote.runs.stage import StageTimer

            meta = sink._read(m.STAGE_BY_NAME["metadata"])
            rec = StageTimer(8, "store")
            with rec:
                store.store(ctx, rec, tree, meta, None)
    return uuid.UUID(doc.source.document_id), tree.doc.text, embedded


def test_lease_retrieval(pool, keys, lease, db_settings):
    from footnote.ingest.tokens import count_tokens

    did, text, embedded = lease
    lex = anc.load_lexicon(db_settings)
    r = db_settings.retrieval
    with pool.connection() as conn:
        scope = resolve_scope(conn, session_id=None, document_ids=[did], keys=keys)
        assert scope.document_ids == [did]
        _, refusal = law_check(anc.parse_anchors("Ist das nach dem StGB strafbar?", lex), scope)
        assert refusal is not None and refusal.codes == ["law_not_in_scope:STGB"]
        for law in scope.cited_laws:  # every law the lease cites passes the check
            checks, refusal = law_check(anc.parse_anchors(f"§ 1 {law}", lex), scope)
            assert refusal is None and checks[0].status in (LawStatus.CITED, LawStatus.HELD)

        store = Bm25Store()
        assert store.ensure_scope(conn, scope, keys=keys, settings=db_settings) == 1
        query = "Wie lange ist die Kündigungsfrist und wie hoch ist die Kaution?"

        def once():
            qa = anc.parse_anchors(query, lex)
            a = anc.anchor_arm(conn, qa, scope, keys=keys, top_k=r.top_k_per_arm)
            b, _ = store.search(query, scope, top_k=r.top_k_per_arm)
            arms = [a, b]
            if embedded:
                d, _ = dense_search(conn, query, scope, top_k=r.top_k_per_arm, settings=db_settings)
                assert d.status == StageStatus.OK and d.hits
                arms.append(d)
            fused = fuse(arms, k=r.rrf_k, weights=r.weights, facts=store.facts, limit=r.top_k_per_arm)
            sel = select(
                conn,
                fused,
                budget_tokens=6000,
                max_passages=12,
                keys=keys,
                count_tokens=lambda t: count_tokens(t, db_settings),
            )
            return b, fused, sel

        b, fused, sel = once()
        assert b.status == StageStatus.OK and b.hits, "BM25 finds the lease's notice / deposit clauses"
        assert sel.passages and sel.used_tokens <= 6000
        for p in sel.passages:
            assert p.text == text[p.char_start : p.char_end]  # Passage.text is the stored chunk text, a slice
        if embedded:
            g = grade(fused, ok_min=r.grade_ok_min, low_min=r.grade_low_min, top_n=r.fused_top_k)
            assert g.signal is not None
        _, fused2, sel2 = once()
        assert [h.model_dump(exclude={"ms"}) for h in fused] == [h.model_dump(exclude={"ms"}) for h in fused2]
        assert [p.model_dump() for p in sel.passages] == [p.model_dump() for p in sel2.passages]
