"""Startup janitor (plan 6, 9.3 step 5): finish sessions left in `deleting` and recover stale jobs.

Runs at worker start (P2) and via `footnote db janitor`. Stale = `running` with `locked_at` older than
`worker.stale_lock_minutes`: requeued while attempts < `worker.max_attempts`, otherwise failed with
`attempts_exhausted`.
"""

from __future__ import annotations

import argparse
import sys

from psycopg_pool import ConnectionPool

from footnote.crypto.keys import KeyManager
from footnote.db.repos import jobs
from footnote.db.session_delete import delete_session


def _pool(pool: ConnectionPool | None) -> ConnectionPool:
    if pool is not None:
        return pool
    from footnote.db.pool import get_pool

    return get_pool()


def finish_pending_deletes(*, pool: ConnectionPool | None = None, keys: KeyManager | None = None) -> int:
    pool = _pool(pool)
    with pool.connection() as conn:
        ids = [
            r[0]
            for r in conn.execute("SELECT id FROM sessions WHERE status = 'deleting' ORDER BY updated_at")
        ]
    return sum(1 for sid in ids if delete_session(sid, pool=pool, keys=keys))


def _worker_settings() -> tuple[int, int]:
    from footnote.settings import get_settings

    w = get_settings().worker
    return w.stale_lock_minutes, w.max_attempts


def requeue_stale_jobs(*, pool: ConnectionPool | None = None) -> int:
    stale, max_attempts = _worker_settings()
    with _pool(pool).connection() as conn:
        return jobs.requeue_stale(conn, stale_minutes=stale, max_attempts=max_attempts)


def fail_exhausted_jobs(*, pool: ConnectionPool | None = None) -> int:
    stale, max_attempts = _worker_settings()
    with _pool(pool).connection() as conn:
        return jobs.fail_exhausted(conn, stale_minutes=stale, max_attempts=max_attempts)


def run_janitor() -> dict[str, int]:
    return {
        "sessions_deleted": finish_pending_deletes(),
        "jobs_requeued": requeue_stale_jobs(),
        "jobs_failed": fail_exhausted_jobs(),
    }


def cli_janitor(args: argparse.Namespace) -> int:
    try:
        counts = run_janitor()
    except Exception as exc:  # noqa: BLE001 - type name only: messages can carry connection details
        print(f"footnote db janitor: failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(" ".join(f"{k}={v}" for k, v in counts.items()))
    return 0
