"""Synchronous psycopg 3 connection pool (brief S2). FastAPI routes touching the DB are plain `def`.

`connection()` commits on success and rolls back on an exception. Each new connection registers the
pgvector types when the extension exists (before `footnote db migrate` it does not; the repos never depend on
the registration because they cast vectors through text).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)

_POOL: ConnectionPool | None = None
_POOL_LOCK = threading.Lock()


def _configure(conn: psycopg.Connection) -> None:
    from pgvector.psycopg import register_vector

    try:
        register_vector(conn)
    except psycopg.ProgrammingError:  # extension not created yet
        log.debug("pgvector type not found; connection used without vector registration")
    finally:
        if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
            conn.rollback()


def create_pool(
    conninfo: str, min_size: int = 1, max_size: int = 8, *, timeout: float = 30.0
) -> ConnectionPool:
    """`timeout`: how long `connection()` waits for a free or new connection before PoolTimeout."""
    return ConnectionPool(
        conninfo,
        min_size=min_size,
        max_size=max(max_size, min_size, 1),
        timeout=timeout,
        configure=_configure,
        name="footnote",
        open=True,
    )


def get_pool() -> ConnectionPool:
    """Process singleton built from get_settings()."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            from footnote.settings import get_settings

            s = get_settings()
            # Fail within two connect timeouts when the database is down (health, janitor, CLI).
            _POOL = create_pool(
                s.db_conninfo(), s.db.pool_min, s.db.pool_max, timeout=2.0 * s.db.connect_timeout_s
            )
        return _POOL


def close_pool() -> None:
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None:
            _POOL.close()
        _POOL = None


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """A pooled connection; commits on success, rolls back on error."""
    with get_pool().connection() as conn:
        yield conn


def ping(timeout_s: float = 2.0) -> bool:
    """True when a pooled connection answers SELECT 1 within the timeout. Never raises."""
    try:
        with get_pool().connection(timeout=timeout_s) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:  # noqa: BLE001 - health check: any failure means down
        return False
