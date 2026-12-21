"""jobs: the ingest queue (plan 4.1, 6). Claimed with FOR UPDATE SKIP LOCKED; no encrypted columns.

`finish` / `fail` only move a job that is still `running`, so a job cancelled by session delete stays
cancelled even if the worker finishes it afterwards.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from footnote.db.repos._codes import check_code
from footnote.types import JobState

_COLS = "id, kind, document_id, state, attempts, locked_at, error_code"
EXHAUSTED_CODE = "attempts_exhausted"


@dataclass(frozen=True)
class JobRow:
    id: int
    kind: str
    document_id: uuid.UUID
    state: JobState
    attempts: int
    locked_at: datetime | None
    error_code: str | None


def _row(r: dict[str, Any]) -> JobRow:
    return JobRow(**{**r, "state": JobState(r["state"])})


def enqueue(conn: psycopg.Connection, *, kind: str, document_id: uuid.UUID) -> int:
    r = conn.execute("INSERT INTO jobs (kind, document_id) VALUES (%s, %s) RETURNING id", (kind, document_id))
    return r.fetchone()[0]


def get(conn: psycopg.Connection, job_id: int) -> JobRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} FROM jobs WHERE id = %s", (job_id,))
        .fetchone()
    )
    return _row(r) if r else None


def claim_next(conn: psycopg.Connection) -> JobRow | None:
    """Oldest queued job whose session (if any) is not deleting: running, attempts + 1, locked now."""
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "UPDATE jobs SET state = 'running', attempts = attempts + 1, locked_at = now() "
            "WHERE id = (SELECT j.id FROM jobs j WHERE j.state = 'queued' AND NOT EXISTS ("
            "SELECT 1 FROM documents d JOIN sessions s ON s.id = d.session_id "
            "WHERE d.id = j.document_id AND s.status = 'deleting') "
            f"ORDER BY j.id LIMIT 1 FOR UPDATE OF j SKIP LOCKED) RETURNING {_COLS}"
        )
        .fetchone()
    )
    return _row(r) if r else None


def finish(conn: psycopg.Connection, job_id: int) -> bool:
    cur = conn.execute(
        "UPDATE jobs SET state = 'done', locked_at = NULL, error_code = NULL WHERE id = %s AND state = 'running'",
        (job_id,),
    )
    return cur.rowcount > 0


def fail(conn: psycopg.Connection, job_id: int, error_code: str) -> bool:
    """Fail a running job with a code (CodeError for anything else, including None)."""
    if error_code is None:
        raise TypeError("jobs.fail needs an error code")
    check_code(error_code, "jobs.error_code")
    cur = conn.execute(
        "UPDATE jobs SET state = 'failed', locked_at = NULL, error_code = %s WHERE id = %s AND state = 'running'",
        (error_code, job_id),
    )
    return cur.rowcount > 0


def cancel_for_session(conn: psycopg.Connection, sid: uuid.UUID) -> int:
    """Cancel queued and running jobs of the session's uploads (9.3 step 2)."""
    cur = conn.execute(
        "UPDATE jobs SET state = 'cancelled', locked_at = NULL WHERE state IN ('queued', 'running') "
        "AND document_id IN (SELECT id FROM documents WHERE session_id = %s)",
        (sid,),
    )
    return cur.rowcount


def requeue_stale(conn: psycopg.Connection, *, stale_minutes: int, max_attempts: int) -> int:
    """Running jobs locked longer than `stale_minutes` with attempts left go back to queued."""
    cur = conn.execute(
        "UPDATE jobs SET state = 'queued', locked_at = NULL WHERE state = 'running' "
        "AND locked_at < now() - make_interval(mins => %s) AND attempts < %s",
        (stale_minutes, max_attempts),
    )
    return cur.rowcount


def fail_exhausted(conn: psycopg.Connection, *, stale_minutes: int, max_attempts: int) -> int:
    """Stale running jobs with no attempts left fail with `attempts_exhausted`."""
    cur = conn.execute(
        "UPDATE jobs SET state = 'failed', locked_at = NULL, error_code = %s WHERE state = 'running' "
        "AND locked_at < now() - make_interval(mins => %s) AND attempts >= %s",
        (EXHAUSTED_CODE, stale_minutes, max_attempts),
    )
    return cur.rowcount
