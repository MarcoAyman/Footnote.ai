"""sessions: one row per chat session; the title is encrypted under the session's own DEK (plan 6, 9.1).

Sessions in `deleting` are hidden from `get`, `list_active` and `update` (9.3 step 1); `is_deleting` lets the
API answer 409 session_deleting instead of 404. A deleting session never goes back to another status.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from footnote.crypto.keys import KeyManager
from footnote.db.repos._codec import seal, unseal
from footnote.types import Provider, SessionStatus, new_random_id

_COLS = "id, title_enc, provider, thinking, key_id, status, turn_count, created_at, updated_at"


@dataclass(frozen=True)
class SessionRow:
    id: uuid.UUID
    title: str
    provider: Provider
    thinking: bool
    key_id: str
    status: SessionStatus
    turn_count: int
    created_at: datetime
    updated_at: datetime


def _row(keys: KeyManager, r: dict[str, Any]) -> SessionRow:
    dek = keys.dek(r["key_id"])
    return SessionRow(
        id=r["id"],
        title=unseal(dek, "sessions", "title_enc", (r["id"],), r["title_enc"]) or "",
        provider=Provider(r["provider"]),
        thinking=r["thinking"],
        key_id=r["key_id"],
        status=SessionStatus(r["status"]),
        turn_count=r["turn_count"],
        created_at=r["created_at"],
        updated_at=r["updated_at"],
    )


def create(
    conn: psycopg.Connection,
    *,
    keys: KeyManager,
    title: str,
    provider: Provider = Provider.OLLAMA,
    thinking: bool = False,
) -> SessionRow:
    """New session with a fresh DEK (stored in the keystore before the row is written)."""
    sid = new_random_id()
    key_id = keys.create_session_key()
    try:
        r = (
            conn.cursor(row_factory=dict_row)
            .execute(
                f"INSERT INTO sessions (id, title_enc, provider, thinking, key_id) VALUES (%s, %s, %s, %s, %s) "
                f"RETURNING {_COLS}",
                (
                    sid,
                    seal(keys.dek(key_id), "sessions", "title_enc", (sid,), title),
                    Provider(provider).value,
                    thinking,
                    key_id,
                ),
            )
            .fetchone()
        )
    except BaseException:
        keys.destroy(key_id)
        raise
    return _row(keys, r)


def get(conn: psycopg.Connection, sid: uuid.UUID, *, keys: KeyManager) -> SessionRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} FROM sessions WHERE id = %s AND status <> 'deleting'", (sid,))
        .fetchone()
    )
    return _row(keys, r) if r else None


def list_active(conn: psycopg.Connection, *, keys: KeyManager) -> list[SessionRow]:
    """Every session not being deleted, newest first."""
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} FROM sessions WHERE status <> 'deleting' ORDER BY created_at DESC, id")
        .fetchall()
    )
    return [_row(keys, r) for r in rows]


def update(
    conn: psycopg.Connection,
    sid: uuid.UUID,
    *,
    keys: KeyManager,
    title: str | None = None,
    provider: Provider | None = None,
    thinking: bool | None = None,
) -> SessionRow | None:
    """Change the given fields; None leaves a field as it is. None if missing or deleting."""
    found = conn.execute(
        "SELECT key_id FROM sessions WHERE id = %s AND status <> 'deleting' FOR UPDATE", (sid,)
    ).fetchone()
    if found is None:
        return None
    title_enc = seal(keys.dek(found[0]), "sessions", "title_enc", (sid,), title)
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "UPDATE sessions SET title_enc = COALESCE(%s, title_enc), provider = COALESCE(%s, provider), "
            f"thinking = COALESCE(%s, thinking), updated_at = now() WHERE id = %s RETURNING {_COLS}",
            (title_enc, Provider(provider).value if provider is not None else None, thinking, sid),
        )
        .fetchone()
    )
    return _row(keys, r)


def set_status(conn: psycopg.Connection, sid: uuid.UUID, status: SessionStatus) -> bool:
    """False if the session is missing or already deleting (deleting is final)."""
    cur = conn.execute(
        "UPDATE sessions SET status = %s, updated_at = now() WHERE id = %s AND status <> 'deleting'",
        (SessionStatus(status).value, sid),
    )
    return cur.rowcount > 0


def is_deleting(conn: psycopg.Connection, sid: uuid.UUID) -> bool:
    r = conn.execute("SELECT status = 'deleting' FROM sessions WHERE id = %s", (sid,)).fetchone()
    return bool(r and r[0])


def key_id_for(conn: psycopg.Connection, sid: uuid.UUID) -> str | None:
    """The session's key id, None if missing or deleting."""
    r = conn.execute("SELECT key_id FROM sessions WHERE id = %s AND status <> 'deleting'", (sid,)).fetchone()
    return r[0] if r else None


def document_count(conn: psycopg.Connection, sid: uuid.UUID) -> int:
    """Attached library documents + the session's own uploads."""
    r = conn.execute(
        "SELECT (SELECT count(*) FROM session_documents WHERE session_id = %(s)s) "
        "+ (SELECT count(*) FROM documents WHERE session_id = %(s)s)",
        {"s": sid},
    ).fetchone()
    return int(r[0]) if r else 0
