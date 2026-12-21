"""Session delete in the plan 9.3 order (S9: runs synchronously in the DELETE request; the janitor reuses it).

1. ``status = deleting`` and commit: the session is hidden at once and new requests get 409.
2. Call every registered evictor ``fn(session_id, key_id)`` (BM25 postings, page renders: P4), evict the
   unwrapped DEK, cancel the session's queued and running jobs.
3. Destroy the wrapped key in the keystore (crypto-shredding; secure_delete zeroes the freed page).
4. Remove the upload blobs, cascade-delete the rows, then VACUUM the affected tables.

Every step is idempotent, so a crash at any point leaves the session in ``deleting`` and the janitor finishes it.
Evictor failures are logged by exception type only and do not stop the delete.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable

from psycopg import sql
from psycopg_pool import ConnectionPool

from footnote.crypto.blobs import remove_blob
from footnote.crypto.keys import KeyManager
from footnote.db.repos import documents, jobs

log = logging.getLogger(__name__)

Evictor = Callable[[uuid.UUID, str], None]
_EVICTORS: list[Evictor] = []

VACUUM_TABLES = (
    "sessions",
    "documents",
    "session_documents",
    "pages",
    "chunks",
    "turns",
    "notes",
    "traces",
    "jobs",
)


def register_evictor(fn: Evictor) -> None:
    """Register an in-process cache evictor, called with (session_id, key_id) at step 2."""
    if fn not in _EVICTORS:
        _EVICTORS.append(fn)


def unregister_evictor(fn: Evictor) -> None:
    if fn in _EVICTORS:
        _EVICTORS.remove(fn)


def delete_session(
    session_id: uuid.UUID, *, pool: ConnectionPool | None = None, keys: KeyManager | None = None
) -> bool:
    """Shred a session and everything that belongs to it. False if the session does not exist."""
    if pool is None:
        from footnote.db.pool import get_pool

        pool = get_pool()
    if keys is None:
        from footnote.crypto.keys import get_key_manager

        keys = get_key_manager()

    # 1. hide it (committed on leaving the block)
    with pool.connection() as conn:
        row = conn.execute(
            "UPDATE sessions SET status = 'deleting', updated_at = now() WHERE id = %s RETURNING key_id",
            (session_id,),
        ).fetchone()
        if row is None:
            return False
        key_id: str = row[0]
        upload_ids = documents.session_document_ids(conn, session_id)

    # 2. evict in-process caches, cancel jobs
    for fn in _EVICTORS.copy():
        try:
            fn(session_id, key_id)
        except Exception as exc:  # noqa: BLE001 - a broken cache must not keep the data alive
            log.warning("session delete: evictor failed (%s)", type(exc).__name__)
    keys.evict(key_id)
    with pool.connection() as conn:
        jobs.cancel_for_session(conn, session_id)

    # 3. crypto-shred
    keys.destroy(key_id)

    # 4. blobs first (a crash leaves rows the janitor can still find), then rows, then VACUUM
    for did in upload_ids:
        remove_blob(did)
    with pool.connection() as conn:
        conn.execute("DELETE FROM sessions WHERE id = %s", (session_id,))
    with pool.connection() as conn:
        conn.autocommit = True
        try:
            for table in VACUUM_TABLES:
                conn.execute(sql.SQL("VACUUM {}").format(sql.Identifier(table)))
        finally:
            conn.autocommit = False
    return True
