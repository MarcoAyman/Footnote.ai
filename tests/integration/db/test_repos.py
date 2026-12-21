"""db/repos/*: encrypt on write, decrypt on read, AAD binds values to their row, scope and queue rules."""

import os
import threading
import uuid
from datetime import date

import numpy as np
import pytest

from footnote.crypto.cipher import CryptoError, hmac_hex
from footnote.db.repos import chunks, documents, jobs, notes, runs, sessions, traces, turns
from footnote.db.repos.chunks import ChunkIn
from footnote.db.repos.documents import PageIn
from footnote.types import (
    DocumentScope,
    DocumentStatus,
    JobState,
    Provider,
    RefusalReason,
    SessionStatus,
    StageStatus,
    TurnStatus,
    chunk_display_id,
    library_document_id,
)


def _pdf() -> bytes:
    return b"%PDF-1.7 " + os.urandom(16)


def _chunk(ordinal, text="Text", **kw):
    base = {
        "ordinal": ordinal,
        "level": "leaf",
        "kind": "norm",
        "text": text,
        "page_start": 1,
        "page_end": 1,
        "char_start": 0,
        "char_end": len(text),
        "tokens": 3,
    }
    return ChunkIn(**{**base, **kw})


# --- sessions --------------------------------------------------------------------------------------


def test_session_crud(conn, keys):
    s = sessions.create(conn, keys=keys, title="Mietrecht Frage", thinking=True)
    assert s.title == "Mietrecht Frage" and s.provider is Provider.OLLAMA and s.thinking
    assert s.status is SessionStatus.ACTIVE and s.turn_count == 0
    raw = conn.execute("SELECT title_enc FROM sessions WHERE id = %s", (s.id,)).fetchone()[0]
    assert b"Mietrecht" not in raw and raw[0] == 1
    assert sessions.get(conn, s.id, keys=keys) == s
    u = sessions.update(conn, s.id, keys=keys, title="Neu", provider=Provider.NVIDIA)
    assert (u.title, u.provider, u.thinking) == ("Neu", Provider.NVIDIA, True)
    assert s.id in {x.id for x in sessions.list_active(conn, keys=keys)}
    assert sessions.set_status(conn, s.id, SessionStatus.COMPACTING)
    assert sessions.get(conn, s.id, keys=keys).status is SessionStatus.COMPACTING
    assert not sessions.is_deleting(conn, s.id)
    assert sessions.set_status(conn, s.id, SessionStatus.DELETING)
    assert sessions.is_deleting(conn, s.id)
    assert sessions.get(conn, s.id, keys=keys) is None
    assert s.id not in {x.id for x in sessions.list_active(conn, keys=keys)}
    assert sessions.update(conn, s.id, keys=keys, title="x") is None
    assert not sessions.set_status(conn, s.id, SessionStatus.ACTIVE)  # deleting is final
    assert sessions.get(conn, uuid.uuid4(), keys=keys) is None


def test_session_insert_failure_destroys_its_key(conn, keys, monkeypatch):
    created = []
    real = keys.create_session_key
    monkeypatch.setattr(keys, "create_session_key", lambda: created.append(real()) or created[-1])
    with pytest.raises(ValueError):
        sessions.create(conn, keys=keys, title="t", provider="bogus")  # type: ignore[arg-type]
    assert created and keys.keystore.get(created[0]) is None


def test_value_moved_to_another_row_fails_to_decrypt(conn, keys):
    a = sessions.create(conn, keys=keys, title="A")
    b = sessions.create(conn, keys=keys, title="B")
    # Same DEK for both rows, then a's ciphertext copied into b: only the AAD (pk) differs.
    conn.execute(
        "UPDATE sessions SET key_id = %s, title_enc = (SELECT title_enc FROM sessions WHERE id = %s) WHERE id = %s",
        (a.key_id, a.id, b.id),
    )
    with pytest.raises(CryptoError):
        sessions.get(conn, b.id, keys=keys)
    conn.rollback()


# --- documents + pages -----------------------------------------------------------------------------


def test_library_document(conn, keys):
    pdf = _pdf()
    d = documents.insert_library(
        conn,
        keys=keys,
        file_bytes=pdf,
        name="bgb.pdf",
        title="BGB",
        family="law",
        law_abbr="BGB",
        case_no="VIII ZR 1/20",
        decided_on=date(2020, 1, 2),
    )
    import hashlib

    assert d.id == library_document_id(hashlib.sha256(pdf).hexdigest())
    assert d.scope is DocumentScope.LIBRARY and d.session_id is None and d.key_id == "library"
    assert (d.name, d.title, d.case_no) == ("bgb.pdf", "BGB", "VIII ZR 1/20")
    assert d.file_hmac == hmac_hex(keys.dek("library"), pdf)
    assert d.case_no_hmac == documents.case_no_hmac(keys.dek("library"), " viii  zr 1/20 ")
    assert d.status is DocumentStatus.QUEUED and d.warnings == {}
    assert documents.get(conn, d.id, keys=keys) == d
    assert d.id in {x.id for x in documents.list_library(conn, keys=keys)}
    assert documents.set_status(conn, d.id, DocumentStatus.FAILED, stage="parse", error_code="parse_failed")
    g = documents.get(conn, d.id, keys=keys)
    assert (g.status, g.stage, g.error_code) == (DocumentStatus.FAILED, "parse", "parse_failed")
    documents.set_status(conn, d.id, DocumentStatus.READY)
    g = documents.get(conn, d.id, keys=keys)
    assert (g.status, g.stage, g.error_code) == (DocumentStatus.READY, "parse", None)
    assert documents.set_metadata(
        conn, d.id, keys=keys, title="BGB neu", pages=12, searchable=True, warnings={"w": 1}
    )
    g = documents.get(conn, d.id, keys=keys)
    assert (g.title, g.pages, g.searchable, g.warnings) == ("BGB neu", 12, True, {"w": 1})
    with pytest.raises(TypeError):
        documents.set_metadata(conn, d.id, keys=keys, name_enc=b"x")


def test_upload_scope_attach_detach(conn, keys):
    s = sessions.create(conn, keys=keys, title="s")
    other = sessions.create(conn, keys=keys, title="o")
    lib = documents.insert_library(conn, keys=keys, file_bytes=_pdf(), name="lib.pdf")
    pdf = _pdf()
    up = documents.insert_upload(conn, keys=keys, session_id=s.id, file_bytes=pdf, name="mein-vertrag.pdf")
    assert up.scope is DocumentScope.SESSION and up.session_id == s.id and up.key_id == s.key_id
    assert up.sha256 is None and up.file_hmac == hmac_hex(keys.dek(s.key_id), pdf)
    assert documents.ids_in_scope(conn, s.id) == {up.id}
    assert documents.attach(conn, s.id, lib.id) and documents.attach(conn, s.id, lib.id)
    assert not documents.attach(conn, s.id, up.id)  # uploads are never attached
    assert documents.ids_in_scope(conn, s.id) == {up.id, lib.id}
    assert documents.ids_in_scope(conn, other.id) == set()
    assert [d.id for d in documents.list_for_session(conn, s.id, keys=keys)] == [lib.id, up.id]
    assert documents.detach(conn, s.id, lib.id) and not documents.detach(conn, s.id, lib.id)
    assert documents.ids_in_scope(conn, s.id) == {up.id}
    sessions.set_status(conn, s.id, SessionStatus.DELETING)
    assert documents.get(conn, up.id, keys=keys) is None
    assert documents.ids_in_scope(conn, s.id) == set()
    assert documents.list_for_session(conn, s.id, keys=keys) == []
    with pytest.raises(LookupError):
        documents.insert_upload(conn, keys=keys, session_id=s.id, file_bytes=pdf, name="x")


def test_pages(conn, keys):
    lib = documents.insert_library(conn, keys=keys, file_bytes=_pdf(), name="p.pdf")
    n = documents.insert_pages(
        conn,
        dek=keys.dek(lib.key_id),
        document_id=lib.id,
        pages=[
            PageIn(1, "text", "Seite eins", printed_page="i", width=595.0, height=842.0),
            PageIn(2, "skip"),
        ],
    )
    assert n == 2
    p = documents.get_page(conn, lib.id, 1, keys=keys)
    assert (p.text, p.printed_page, p.lane, p.width) == ("Seite eins", "i", "text", 595.0)
    assert documents.get_page(conn, lib.id, 2, keys=keys).text is None
    assert documents.get_page(conn, lib.id, 3, keys=keys) is None


# --- chunks ----------------------------------------------------------------------------------------


def test_chunks_round_trip_with_embedding(conn, keys):
    lib = documents.insert_library(conn, keys=keys, file_bytes=_pdf(), name="c.pdf")
    vec = np.random.default_rng(7).standard_normal(1024).astype(np.float32)
    rows = [
        _chunk(0, "Elternteil", level="parent", trail="BGB > § 535"),
        _chunk(
            1,
            "§ 535 Abs. 1 Satz 1",
            parent_ordinal=0,
            anchor_law="BGB",
            anchor_section="535",
            anchor_para="1",
            ref_laws=("BGB", "ZPO"),
            flags=("x",),
            embedding=vec,
        ),
    ]
    assert chunks.insert_many(conn, dek=keys.dek(lib.key_id), document_id=lib.id, rows=rows) == 2
    got = chunks.list_for_document(conn, lib.id, keys=keys, with_embedding=True)
    assert [c.ordinal for c in got] == [0, 1]
    assert got[0].trail == "BGB > § 535" and got[0].embedding is None
    leaf = got[1]
    assert leaf.text == "§ 535 Abs. 1 Satz 1" and leaf.ref_laws == ("BGB", "ZPO") and leaf.parent_ordinal == 0
    assert leaf.display_id == chunk_display_id(lib.id, 1)
    assert np.array_equal(leaf.embedding, vec)
    assert [c.ordinal for c in chunks.list_for_document(conn, lib.id, keys=keys, level="leaf")] == [1]
    by_id = chunks.get_by_display_id(conn, leaf.display_id, keys=keys)
    assert by_id == leaf and by_id.embedding is not None
    assert chunks.get_by_display_id(conn, leaf.display_id, keys=keys, scope={uuid.uuid4()}) is None
    assert chunks.get_by_display_id(conn, leaf.display_id, keys=keys, scope={lib.id}) == leaf
    assert chunks.get_by_display_id(conn, chunk_display_id(lib.id, 99), keys=keys) is None
    assert chunks.set_embeddings(conn, lib.id, {0: vec * 2}) == 1
    assert np.allclose(
        chunks.list_for_document(conn, lib.id, keys=keys, with_embedding=True)[0].embedding, vec * 2
    )
    raw = conn.execute("SELECT text_enc, trail_enc FROM chunks WHERE document_id = %s", (lib.id,)).fetchall()
    assert all(b"535" not in (t or b"") + (tr or b"") for t, tr in raw)


def test_chunk_ciphertext_moved_to_another_ordinal_fails(conn, keys):
    lib = documents.insert_library(conn, keys=keys, file_bytes=_pdf(), name="m.pdf")
    chunks.insert_many(
        conn, dek=keys.dek(lib.key_id), document_id=lib.id, rows=[_chunk(0, "a"), _chunk(1, "b")]
    )
    conn.execute(
        "UPDATE chunks SET text_enc = (SELECT text_enc FROM chunks WHERE document_id = %s AND ordinal = 0) "
        "WHERE document_id = %s AND ordinal = 1",
        (lib.id, lib.id),
    )
    with pytest.raises(CryptoError):
        chunks.list_for_document(conn, lib.id, keys=keys)
    conn.rollback()


# --- turns + notes + traces ------------------------------------------------------------------------


def test_turns_and_notes(conn, keys):
    s = sessions.create(conn, keys=keys, title="t")
    scope = [uuid.uuid4()]
    t1 = turns.create(
        conn, keys=keys, session_id=s.id, question="Frage 1?", provider=Provider.OLLAMA, scope_ids=scope
    )
    t2 = turns.create(
        conn, keys=keys, session_id=s.id, question="Frage 2?", provider=Provider.NVIDIA, think=True
    )
    assert (t1.seq, t2.seq) == (1, 2) and t1.status is TurnStatus.RUNNING and t1.scope_ids == tuple(scope)
    assert sessions.get(conn, s.id, keys=keys).turn_count == 2
    ok = turns.finish(
        conn,
        t1.id,
        keys=keys,
        status=TurnStatus.ANSWERED,
        answer="Antwort",
        citations=[{"id": "abcd1234:00001"}],
        reasoning="weil",
        rewrite="Frage eins",
        model="m",
        fallback=[{"reason": "throttled"}],
        prompt_tokens=10,
        completion_tokens=5,
        est_tokens=12,
        latency_ms=900,
    )
    assert ok
    g = turns.get(conn, t1.id, keys=keys)
    assert (g.answer, g.citations, g.reasoning, g.rewrite, g.model) == (
        "Antwort",
        [{"id": "abcd1234:00001"}],
        "weil",
        "Frage eins",
        "m",
    )
    assert g.fallback == [{"reason": "throttled"}] and g.latency_ms == 900
    turns.finish(
        conn, t2.id, keys=keys, status=TurnStatus.REFUSED, refusal_reason=RefusalReason.CODE_NO_EVIDENCE
    )
    assert turns.get(conn, t2.id, keys=keys).refusal_reason is RefusalReason.CODE_NO_EVIDENCE
    assert [t.seq for t in turns.list_for_session(conn, s.id, keys=keys)] == [1, 2]
    n = notes.insert(conn, keys=keys, turn_id=t1.id, session_id=s.id, note="Notiz", model="m")
    assert n.note == "Notiz"
    notes.insert(conn, keys=keys, turn_id=t2.id, session_id=s.id, why_null_code="refused")
    n2 = notes.insert(conn, keys=keys, turn_id=t1.id, session_id=s.id, note="Notiz 2")
    assert n2.note == "Notiz 2"
    assert [x.turn_id for x in notes.list_for_session(conn, s.id, keys=keys)] == [t1.id, t2.id]
    assert notes.get(conn, t2.id, keys=keys).note is None
    sessions.set_status(conn, s.id, SessionStatus.DELETING)
    assert turns.get(conn, t1.id, keys=keys) is None
    with pytest.raises(LookupError):
        turns.create(conn, keys=keys, session_id=s.id, question="q", provider=Provider.OLLAMA)
    assert not turns.finish(conn, t1.id, keys=keys, status=TurnStatus.FAILED)


def test_traces(conn, keys):
    s = sessions.create(conn, keys=keys, title="t")
    dek = keys.dek(s.key_id)
    subject_id = uuid.uuid4()
    traces.insert(
        conn,
        dek=dek,
        subject="turn",
        subject_id=subject_id,
        stage=1,
        name="retrieve",
        status=StageStatus.OK,
        ms=12,
        summary={"hits": 3},
        payload={"q": "geheim"},
        session_id=s.id,
    )
    traces.insert(
        conn, dek=dek, subject="turn", subject_id=subject_id, stage=0, name="rewrite", status="warn"
    )
    got = traces.list_for_subject(conn, "turn", subject_id, dek=dek)
    assert [(t.stage, t.name) for t in got] == [(0, "rewrite"), (1, "retrieve")]
    assert got[1].payload == {"q": "geheim"} and got[1].summary == {"hits": 3} and got[0].payload is None
    assert traces.get(conn, got[1].id, dek=dek) == got[1]
    with pytest.raises(CryptoError):
        traces.get(conn, got[1].id, dek=os.urandom(32))
    with pytest.raises(ValueError):
        traces.insert(conn, dek=dek, subject="run", subject_id=subject_id, stage=0, name="x", status="ok")


# --- jobs ------------------------------------------------------------------------------------------


def test_job_lifecycle(conn, keys):
    lib = documents.insert_library(conn, keys=keys, file_bytes=_pdf(), name="j.pdf")
    conn.execute("UPDATE jobs SET state = 'done' WHERE state = 'queued'")  # isolate from other tests
    a = jobs.enqueue(conn, kind="ingest", document_id=lib.id)
    b = jobs.enqueue(conn, kind="ingest", document_id=lib.id)
    j = jobs.claim_next(conn)
    assert j.id == a and j.state is JobState.RUNNING and j.attempts == 1 and j.locked_at is not None
    assert jobs.finish(conn, a) and jobs.get(conn, a).state is JobState.DONE
    assert not jobs.finish(conn, a)
    assert jobs.claim_next(conn).id == b
    assert jobs.fail(conn, b, "parse_failed")
    assert (jobs.get(conn, b).state, jobs.get(conn, b).error_code) == (JobState.FAILED, "parse_failed")
    assert jobs.claim_next(conn) is None
    conn.rollback()


def test_cancel_for_session_and_skip_deleting(conn, keys):
    conn.execute("UPDATE jobs SET state = 'done' WHERE state = 'queued'")
    s = sessions.create(conn, keys=keys, title="s")
    up = documents.insert_upload(conn, keys=keys, session_id=s.id, file_bytes=_pdf(), name="u.pdf")
    lib = documents.insert_library(conn, keys=keys, file_bytes=_pdf(), name="l.pdf")
    q = jobs.enqueue(conn, kind="ingest", document_id=up.id)
    r = jobs.enqueue(conn, kind="ingest", document_id=up.id)
    keep = jobs.enqueue(conn, kind="ingest", document_id=lib.id)
    assert jobs.claim_next(conn).id == q
    assert jobs.cancel_for_session(conn, s.id) == 2
    assert {jobs.get(conn, x).state for x in (q, r)} == {JobState.CANCELLED}
    assert not jobs.finish(conn, q)  # worker finishing a cancelled job does not resurrect it
    assert jobs.get(conn, keep).state is JobState.QUEUED
    r2 = jobs.enqueue(conn, kind="ingest", document_id=up.id)
    sessions.set_status(conn, s.id, SessionStatus.DELETING)
    assert jobs.claim_next(conn).id == keep  # the deleting session's job is skipped
    assert jobs.get(conn, r2).state is JobState.QUEUED
    conn.rollback()


def test_claim_skip_locked_across_connections(pool, keys):
    with pool.connection() as c:
        c.execute("UPDATE jobs SET state = 'done' WHERE state = 'queued'")
        lib = documents.insert_library(c, keys=keys, file_bytes=_pdf(), name="k.pdf")
        ids = {jobs.enqueue(c, kind="ingest", document_id=lib.id) for _ in range(2)}
    barrier = threading.Barrier(2)
    claimed = []

    def worker():
        with pool.connection() as c:
            j = jobs.claim_next(c)
            barrier.wait(timeout=5)  # both hold their row lock at the same time
            claimed.append(j.id if j else None)

    ts = [threading.Thread(target=worker) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert set(claimed) == ids


def test_stale_requeue_and_exhaust(conn, keys):
    lib = documents.insert_library(conn, keys=keys, file_bytes=_pdf(), name="s.pdf")
    a = jobs.enqueue(conn, kind="ingest", document_id=lib.id)
    b = jobs.enqueue(conn, kind="ingest", document_id=lib.id)
    conn.execute(
        "UPDATE jobs SET state = 'running', locked_at = now() - interval '20 minutes', attempts = 1 WHERE id = %s",
        (a,),
    )
    conn.execute(
        "UPDATE jobs SET state = 'running', locked_at = now() - interval '20 minutes', attempts = 3 WHERE id = %s",
        (b,),
    )
    assert jobs.requeue_stale(conn, stale_minutes=15, max_attempts=3) >= 1
    assert jobs.fail_exhausted(conn, stale_minutes=15, max_attempts=3) >= 1
    assert jobs.get(conn, a).state is JobState.QUEUED and jobs.get(conn, a).locked_at is None
    assert (jobs.get(conn, b).state, jobs.get(conn, b).error_code) == (JobState.FAILED, jobs.EXHAUSTED_CODE)
    conn.rollback()


# --- runs ------------------------------------------------------------------------------------------


def test_runs(conn):
    rid = f"20261221-101500_eval_{uuid.uuid4().hex[:8]}"
    r = runs.insert(
        conn,
        run_id=rid,
        kind="eval",
        provider=Provider.OLLAMA,
        model="m",
        config_digest="c" * 64,
        git_sha="abc",
    )
    assert r.status == "running" and r.finished_at is None and r.provider is Provider.OLLAMA
    assert runs.finish(conn, rid, status="ok", fingerprint="f" * 64)
    g = runs.get(conn, rid)
    assert (g.status, g.fingerprint) == ("ok", "f" * 64) and g.finished_at is not None
    with pytest.raises(ValueError):
        runs.finish(conn, rid, status="running")  # type: ignore[arg-type]
    assert runs.get(conn, "nope") is None
    ingest = runs.insert(
        conn, run_id=rid + "x", kind="ingest", provider=None, model=None, config_digest="d", git_sha=None
    )
    assert ingest.provider is None
