"""worker/janitor.py: finishes deletes interrupted by a crash; requeues or fails stale jobs."""

import os

import pytest

from footnote.db import session_delete
from footnote.db.repos import documents, jobs, sessions
from footnote.db.session_delete import delete_session
from footnote.types import JobState
from footnote.worker import janitor


class Crash(Exception):
    pass


def _boom(*args, **kwargs):
    raise Crash


def test_crash_after_step_1(pool, keys, full_session, scan, monkeypatch, assert_gone):
    with pool.connection() as c:
        info = full_session(c, keys, "crash1")
    monkeypatch.setattr(session_delete.jobs, "cancel_for_session", _boom)  # dies in step 2
    with pytest.raises(Crash):
        delete_session(info["session_id"], pool=pool, keys=keys)
    monkeypatch.undo()
    with pool.connection() as c:
        assert sessions.is_deleting(c, info["session_id"])
    assert keys.keystore.get(info["key_id"]) is not None  # key not yet destroyed
    assert janitor.finish_pending_deletes(pool=pool, keys=keys) >= 1
    assert_gone(pool, keys, info, scan)


def test_crash_after_step_3(pool, keys, full_session, scan, monkeypatch, assert_gone):
    with pool.connection() as c:
        info = full_session(c, keys, "crash3")
    monkeypatch.setattr(session_delete, "remove_blob", _boom)  # dies at the start of step 4
    with pytest.raises(Crash):
        delete_session(info["session_id"], pool=pool, keys=keys)
    monkeypatch.undo()
    assert keys.keystore.get(info["key_id"]) is None  # shredded
    with pool.connection() as c:
        assert sessions.is_deleting(c, info["session_id"])
        assert c.execute(
            "SELECT count(*) FROM turns WHERE session_id = %s", (info["session_id"],)
        ).fetchone()[0]
    assert janitor.finish_pending_deletes(pool=pool, keys=keys) >= 1
    assert_gone(pool, keys, info, scan)


def test_stale_jobs_and_cli(db_settings, pool, keys, capsys):
    with pool.connection() as c:
        lib = documents.insert_library(c, keys=keys, file_bytes=os.urandom(32), name="j")
        a = jobs.enqueue(c, kind="ingest", document_id=lib.id)
        b = jobs.enqueue(c, kind="ingest", document_id=lib.id)
        fresh = jobs.enqueue(c, kind="ingest", document_id=lib.id)
        stale = "UPDATE jobs SET state = 'running', locked_at = now() - interval '16 minutes', attempts = %s WHERE id = %s"
        c.execute(stale, (2, a))
        c.execute(stale, (3, b))
        c.execute(
            "UPDATE jobs SET state = 'running', locked_at = now(), attempts = 1 WHERE id = %s", (fresh,)
        )
    assert janitor.cli_janitor(None) == 0
    out = capsys.readouterr().out
    assert "sessions_deleted=" in out and "jobs_requeued=" in out and "jobs_failed=" in out
    with pool.connection() as c:
        assert jobs.get(c, a).state is JobState.QUEUED
        assert (jobs.get(c, b).state, jobs.get(c, b).error_code) == (JobState.FAILED, "attempts_exhausted")
        assert jobs.get(c, fresh).state is JobState.RUNNING
        c.execute("UPDATE jobs SET state = 'done' WHERE id = ANY(%s)", ([a, b, fresh],))
    counts = janitor.run_janitor()
    assert set(counts) == {"sessions_deleted", "jobs_requeued", "jobs_failed"}


def test_cli_janitor_reports_type_only(make_settings, capsys):
    from footnote.db.pool import close_pool

    close_pool()
    make_settings({"db": {"port": 1, "connect_timeout_s": 1}}, env={"POSTGRES_PASSWORD": "pw-canary-123"})
    try:
        assert janitor.cli_janitor(None) == 1
    finally:
        close_pool()
    err = capsys.readouterr().err
    assert "failed (" in err and "pw-canary-123" not in err
