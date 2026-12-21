"""store (I8): atomic, replaces on re-ingest, boxes round trip, unsearchable rows, canary never in clear."""

import json
import uuid

import numpy as np
import pytest

from footnote.db.repos import chunks, documents
from footnote.ingest import model as m
from footnote.ingest import store
from footnote.runs.stage import StageTimer


def run_store(ctx, tree, meta, emb):
    rec = StageTimer(8, "store")
    with rec:
        out = store.store(ctx, rec, tree, meta, emb)
    return out, rec


def test_library_round_trip_with_boxes(lib_ctx, artefacts, keys, pool, db_settings):
    tree, meta, emb = artefacts("alpha")
    ctx = lib_ctx()
    out, rec = run_store(ctx, tree, meta, emb)
    assert out.status == "ready" and out.searchable and (out.pages, out.leaves, out.parents) == (2, 2, 1)
    did = uuid.UUID(ctx.source.document_id)
    with pool.connection() as c:
        row = documents.get(c, did, keys=keys)
        assert row.status.value == "ready" and row.searchable and row.pages == 2
        assert row.title == "Vertrag alpha" and row.family == "F11" and row.case_no == "Az alpha"
        assert row.ingest_run_id == "20261221-100000_ingest_abcd1234" and row.fingerprint == out.fingerprint
        page = documents.get_page(c, did, 1, keys=keys)
        assert page.text == tree.doc.text[: tree.doc.page_map.spans[0].char_end]
        want = [tuple(w) for w in tree.doc.page_map.spans[0].words]
        assert len(page.boxes) == len(want) > 0
        assert [b[:2] for b in page.boxes] == [w[:2] for w in want]
        assert page.boxes[0][2:] == pytest.approx(want[0][2:])
        assert documents.get_page(c, did, 2, keys=keys).boxes is None
        rows = chunks.list_for_document(c, did, keys=keys, with_embedding=True)
        assert [r.ordinal for r in rows] == [0, 1, 2] and rows[0].embedding is None
        assert rows[1].trail == "Titel alpha › Abschnitt 1" and rows[1].ref_laws == ("BGB",)
        assert np.allclose(rows[1].embedding, emb.vectors[0], atol=1e-6)
        for r in rows:  # the offset invariant survives storage
            assert r.text == tree.doc.text[r.char_start : r.char_end]
    assert store.is_stored(ctx.source.document_id, out.fingerprint, db_settings)
    assert not store.is_stored(ctx.source.document_id, "0" * 64, db_settings)
    assert rec.detail["leaves"] == 2


def test_reingest_replaces_and_keeps_attachments(lib_ctx, artefacts, keys, pool):
    from footnote.db.repos import sessions

    ctx = lib_ctx()
    tree, meta, emb = artefacts("v1", leaves=2)
    run_store(ctx, tree, meta, emb)
    did = uuid.UUID(ctx.source.document_id)
    with pool.connection() as c:
        s = sessions.create(c, keys=keys, title="s")
        assert documents.attach(c, s.id, did)
    tree2, meta2, emb2 = artefacts("v2", leaves=1)
    out2, _ = run_store(ctx, tree2, meta2, emb2)
    with pool.connection() as c:
        rows = chunks.list_for_document(c, did, keys=keys)
        assert [r.ordinal for r in rows] == [0, 1] and "v2" in rows[1].text
        assert c.execute("SELECT count(*) FROM pages WHERE document_id = %s", (did,)).fetchone()[0] == 2
        assert documents.ids_in_scope(c, s.id) == {did}
        assert documents.get(c, did, keys=keys).fingerprint == out2.fingerprint


def test_store_is_atomic_and_leaves_old_rows(lib_ctx, artefacts, keys, pool):
    ctx = lib_ctx()
    tree, meta, emb = artefacts("old")
    run_store(ctx, tree, meta, emb)
    did = uuid.UUID(ctx.source.document_id)
    tree2, meta2, emb2 = artefacts("new")
    emb2 = m.EmbedResult(
        model=emb2.model,
        digest=emb2.digest,
        ordinals=emb2.ordinals,
        vectors=np.ones((2, 7), dtype=np.float32),
    )  # wrong dims: the INSERT fails midway
    rec = StageTimer(8, "store")
    with pytest.raises(m.IngestFailure) as exc, rec:
        store.store(ctx, rec, tree2, meta2, emb2)
    assert exc.value.code is m.IngestError.STORE_FAILED
    assert not any("new" in n for n in rec.notes if not n.startswith("exception:"))
    with pool.connection() as c:
        row = documents.get(c, did, keys=keys)
        assert row.title == "Vertrag old"  # the whole replace rolled back
        assert len(chunks.list_for_document(c, did, keys=keys)) == 3


def test_failed_first_store_leaves_no_rows(lib_ctx, artefacts, pool):
    ctx = lib_ctx()
    tree, meta, emb = artefacts("x")
    bad = m.EmbedResult(
        model="m", digest="d", ordinals=emb.ordinals, vectors=np.ones((2, 7), dtype=np.float32)
    )
    with pytest.raises(m.IngestFailure) as exc:
        store.store(ctx, StageTimer(8, "store"), tree, meta, bad)
    assert exc.value.code is m.IngestError.STORE_FAILED
    with pool.connection() as c:
        did = uuid.UUID(ctx.source.document_id)
        assert c.execute("SELECT count(*) FROM documents WHERE id = %s", (did,)).fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM pages WHERE document_id = %s", (did,)).fetchone()[0] == 0


def test_unsearchable_document_is_ready_without_chunks(lib_ctx, keys, pool, tmp_path):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument.new()
    pdf.new_page(595, 842)
    path = tmp_path / "blank.pdf"
    pdf.save(path)
    ctx = lib_ctx(path.read_bytes(), searchable=False, unsearchable_reason=m.UnsearchableReason.PII)
    out, _rec = run_store(ctx, None, None, None)
    did = uuid.UUID(ctx.source.document_id)
    assert (out.status, out.searchable, out.pages, out.leaves, out.fingerprint) == (
        "ready",
        False,
        1,
        0,
        None,
    )
    with pool.connection() as c:
        row = documents.get(c, did, keys=keys)
        assert row.status.value == "ready" and not row.searchable and row.unsearchable_reason == "pii"
        assert row.warnings == {"not_searchable": 1} and row.title == "Manifest Titel"
        assert c.execute("SELECT count(*) FROM chunks WHERE document_id = %s", (did,)).fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM pages WHERE document_id = %s", (did,)).fetchone()[0] == 0
    assert store.is_stored(ctx.source.document_id, None, ctx.settings)


def test_warnings_come_from_stage_notes(lib_ctx, artefacts, keys, pool):
    ctx = lib_ctx()
    d = ctx.run_dir / "docs" / ctx.source.document_id
    d.mkdir(parents=True)
    (d / "stage2.json").write_text(json.dumps({"notes": ["empty_page", "lane_fallback:3", "other"]}))
    (d / "stage5.json").write_text(json.dumps({"notes": ["coverage_gap"]}))
    run_store(ctx, *artefacts("w"))
    with pool.connection() as c:
        w = documents.get(c, uuid.UUID(ctx.source.document_id), keys=keys).warnings
    assert w == {"coverage_gap": 1, "empty_page": 1, "lane_fallback": 1}


def test_canary_never_in_clear_after_store(lib_ctx, artefacts, keys, pool):
    canary = f"KANARIE-{uuid.uuid4().hex}-Mieterhoehung"
    ctx = lib_ctx()
    run_store(ctx, *artefacts(canary))
    hex_canary = canary.encode().hex()
    from psycopg import sql

    with pool.connection() as c:
        tables = [r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
        for t in tables:
            for (row,) in c.execute(
                sql.SQL("SELECT row_to_json(x)::text FROM {} x").format(sql.Identifier(t))
            ):
                assert canary not in row and hex_canary not in row, t
        for (blob,) in c.execute("SELECT boxes_enc FROM pages WHERE boxes_enc IS NOT NULL"):
            assert canary.encode() not in bytes(blob)
        got = documents.get_page(c, uuid.UUID(ctx.source.document_id), 1, keys=keys)
        assert canary in got.text and got.boxes
