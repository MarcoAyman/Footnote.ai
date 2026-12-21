"""Clear code columns (plan 4.5): repos reject anything but a code, and migration 003's CHECKs back them up."""

from __future__ import annotations

import os

import psycopg
import pytest

from footnote.db.repos import documents, jobs, sessions, traces, turns
from footnote.db.repos._codes import CodeError
from footnote.types import DocumentStatus, Provider, TurnStatus

TEXT = "Some document text"


@pytest.fixture
def rows(conn, keys):
    s = sessions.create(conn, keys=keys, title="t")
    up = documents.insert_upload(conn, keys=keys, session_id=s.id, file_bytes=os.urandom(16), name="u.pdf")
    t = turns.create(conn, keys=keys, session_id=s.id, question="q", provider=Provider.OLLAMA)
    conn.execute("UPDATE jobs SET state = 'done' WHERE state = 'queued'")  # isolate from other tests
    j = jobs.enqueue(conn, kind="ingest", document_id=up.id)
    assert jobs.claim_next(conn).id == j
    return {"session": s, "upload": up, "turn": t, "job": j, "dek": keys.dek(s.key_id)}


def _rejects(fn):
    with pytest.raises(CodeError) as e:
        fn()
    assert TEXT not in str(e.value)


def test_jobs_fail_rejects_text(conn, rows):
    _rejects(lambda: jobs.fail(conn, rows["job"], TEXT))
    assert jobs.get(conn, rows["job"]).error_code is None
    assert jobs.fail(conn, rows["job"], "parse_failed")


def test_document_status_and_warnings_reject_text(conn, keys, rows):
    did = rows["upload"].id
    _rejects(lambda: documents.set_status(conn, did, DocumentStatus.FAILED, error_code=TEXT))
    _rejects(lambda: documents.set_metadata(conn, did, keys=keys, warnings={TEXT: 1}))
    assert documents.set_status(conn, did, DocumentStatus.FAILED, error_code="parse_failed")
    assert documents.set_metadata(conn, did, keys=keys, warnings={"ocr_low_confidence": 2})


def test_turn_finish_rejects_text(conn, keys, rows):
    tid = rows["turn"].id
    _rejects(lambda: turns.finish(conn, tid, keys=keys, status=TurnStatus.FAILED, error_code=TEXT))
    assert turns.finish(conn, tid, keys=keys, status=TurnStatus.FAILED, error_code="window_overflow")


def test_trace_summary_keys_reject_text(conn, rows):
    def insert(summary):
        return traces.insert(
            conn, dek=rows["dek"], subject="turn", subject_id=rows["turn"].id, stage=0, name="s",
            status="ok", summary=summary,
        )  # fmt: skip

    _rejects(lambda: insert({TEXT: 1}))
    _rejects(lambda: insert({"input": {TEXT: 1}}))
    assert insert({"hits": 3, "input": {"leaves": 2}}).summary == {"hits": 3, "input": {"leaves": 2}}


@pytest.mark.parametrize(
    ("sql", "key"),
    [
        ("UPDATE jobs SET error_code = %s WHERE id = %s", "job"),
        ("UPDATE documents SET error_code = %s WHERE id = %s", "upload"),
        ("UPDATE turns SET error_code = %s WHERE id = %s", "turn"),
        ("UPDATE documents SET warnings = jsonb_build_object(%s::text, 1) WHERE id = %s", "upload"),
        (
            "UPDATE traces SET summary = jsonb_build_object('a', jsonb_build_object(%s::text, 1)) WHERE id = %s",
            "trace",
        ),
    ],
)
def test_check_constraints_back_the_repos(conn, rows, sql, key):
    if key == "trace":
        tr = traces.insert(conn, dek=rows["dek"], subject="turn", subject_id=rows["turn"].id, stage=0, name="s",
                           status="ok")  # fmt: skip
        target = tr.id
    else:
        target = rows[key].id if hasattr(rows[key], "id") else rows[key]
    with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
        conn.execute(sql, (TEXT, target))
    with conn.transaction():
        conn.execute(sql, ("ok_code", target))


def test_migration_003_is_applied(conn):
    expected = {
        "documents_error_code_check",
        "jobs_error_code_check",
        "turns_error_code_check",
        "documents_warnings_keys_check",
        "traces_summary_keys_check",
    }
    found = {
        r[0]
        for r in conn.execute("SELECT conname FROM pg_constraint WHERE conname = ANY(%s)", (list(expected),))
    }
    assert found == expected
