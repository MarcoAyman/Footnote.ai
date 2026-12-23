"""Worker loop: upload -> job -> pipeline (fake early stages, real embed-less store) -> ready with clean traces."""

import functools
import uuid

import pytest

from footnote.db.repos import documents, jobs, sessions, traces
from footnote.ingest import model as m
from footnote.ingest import pipeline
from footnote.worker.loop import work_once

PDF = b"%PDF-1.4 minimal"


def fake_resolve(art, hook=None):
    """Stages 1-7 return canned artefacts (the real ones are tested on their own); stage 8 is the real store."""
    tree, meta, emb = art

    def make(spec):
        def fn(ctx, rec, *deps):
            rec.output = {"n": 1}
            if hook and spec.name == hook[0]:
                hook[1]()
            return {
                "triage": m.TriageResult(pages=[], lanes={}),
                "convert": m.ConvertResult(pages=[], elements=[]),
                "normalise": m.NormaliseResult(pages=[], elements=[], printed_pages={}),
                "tree": tree,
                "chunk": m.ChunkResult(
                    chunker=m.Chunker.GENERIC,
                    chunks=meta.chunks,
                    coverage=m.CoverageAudit(body_chars=1, covered_chars=1, gap_share=0.0),
                ),
                "metadata": meta,
                "embed": emb,
            }[spec.name]

        return fn

    def resolve(target):
        spec = next(s for s in m.DOC_STAGES if s.target == target)
        if spec.name == "store":
            return pipeline._resolve(target)
        return make(spec), 1

    return resolve


def make_upload(pool, keys):
    from footnote.crypto.blobs import write_blob

    with pool.connection() as c:
        s = sessions.create(c, keys=keys, title="t")
        up = documents.insert_upload(c, keys=keys, session_id=s.id, file_bytes=PDF, name="u.pdf")
        write_blob(keys.dek(s.key_id), up.id, PDF)
        job = pipeline.enqueue_upload(c, up.id)
    return s, up, job


@pytest.fixture
def drain(pool):
    """Run the worker until the queue is empty so earlier tests' jobs cannot be claimed in place of ours."""
    while work_once():
        pass


def test_upload_to_ready_with_clean_traces(db_settings, pool, keys, artefacts, monkeypatch, drain):
    canary = f"KANARIE-{uuid.uuid4().hex}"
    s, up, job = make_upload(pool, keys)
    monkeypatch.setattr(
        pipeline,
        "run_document",
        functools.partial(pipeline.run_document, resolve=fake_resolve(artefacts(canary))),
    )
    assert work_once(settings=db_settings) is True
    with pool.connection() as c:
        row = documents.get(c, up.id, keys=keys)
        assert row.status.value == "ready" and row.searchable and row.stage == "store"
        assert row.ingest_run_id is None and row.fingerprint
        assert jobs.get(c, job).state.value == "done"
        rows = traces.list_for_subject(c, "ingest", up.id, dek=keys.dek(s.key_id))
        assert [r.name for r in rows] == [
            "triage",
            "convert",
            "normalise",
            "tree",
            "chunk",
            "metadata",
            "embed",
            "store",
        ]
        raw = c.execute("SELECT summary::text FROM traces WHERE subject_id = %s", (up.id,)).fetchall()
        assert all(canary not in r[0] for r in raw)
        assert rows[-1].payload["name"] == "store"
    assert work_once(settings=db_settings) is False


def test_stage_failure_marks_document_and_job_with_the_code(
    db_settings, pool, keys, artefacts, monkeypatch, drain
):
    _s, up, job = make_upload(pool, keys)
    inner = fake_resolve(artefacts("x"))

    def resolve(target):
        if target.endswith(":embed"):

            def boom(ctx, rec, *d):
                raise m.IngestFailure(m.IngestError.MODEL_UNAVAILABLE)

            return boom, 1
        return inner(target)

    monkeypatch.setattr(pipeline, "run_document", functools.partial(pipeline.run_document, resolve=resolve))
    assert work_once(settings=db_settings)
    with pool.connection() as c:
        row = documents.get(c, up.id, keys=keys)
        assert (row.status.value, row.error_code, row.stage) == ("failed", "model_unavailable", "embed")
        j = jobs.get(c, job)
        assert (j.state.value, j.error_code) == ("failed", "model_unavailable")


def test_session_delete_during_job_leaves_nothing(
    db_settings, pool, keys, artefacts, monkeypatch, drain, scan_tables
):
    from footnote.db.session_delete import delete_session

    s, up, job = make_upload(pool, keys)
    hook = ("normalise", lambda: delete_session(s.id))
    monkeypatch.setattr(
        pipeline,
        "run_document",
        functools.partial(pipeline.run_document, resolve=fake_resolve(artefacts("y"), hook)),
    )
    assert work_once(settings=db_settings)
    with pool.connection() as c:
        assert documents.get(c, up.id, keys=keys) is None
        assert jobs.get(c, job) is None
        for table, rows in scan_tables(c).items():
            for r in rows:
                assert str(up.id) not in r and str(s.id) not in r, table
    from footnote.crypto.blobs import blob_path

    assert not blob_path(up.id).exists()
