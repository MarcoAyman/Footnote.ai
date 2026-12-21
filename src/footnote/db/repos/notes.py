"""notes: the per-turn memory note (plan 8); the note text is encrypted. AAD pk (turn_id); session DEK."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row

from footnote.crypto.keys import KeyManager
from footnote.db.repos._codec import seal, unseal

_COLS = "n.turn_id, n.session_id, n.note_enc, n.why_null_code, n.model, n.created_at, s.key_id"
_FROM = "FROM notes n JOIN sessions s ON s.id = n.session_id AND s.status <> 'deleting' "


@dataclass(frozen=True)
class NoteRow:
    turn_id: uuid.UUID
    session_id: uuid.UUID
    note: str | None
    why_null_code: str | None
    model: str | None
    created_at: datetime


def _row(keys: KeyManager, r: dict[str, Any]) -> NoteRow:
    return NoteRow(
        turn_id=r["turn_id"],
        session_id=r["session_id"],
        note=unseal(keys.dek(r["key_id"]), "notes", "note_enc", (r["turn_id"],), r["note_enc"]),
        why_null_code=r["why_null_code"],
        model=r["model"],
        created_at=r["created_at"],
    )


def insert(
    conn: psycopg.Connection,
    *,
    keys: KeyManager,
    turn_id: uuid.UUID,
    session_id: uuid.UUID,
    note: str | None = None,
    why_null_code: str | None = None,
    model: str | None = None,
) -> NoteRow:
    """Write (or replace) the note of a turn. LookupError if the session is missing or deleting."""
    found = conn.execute(
        "SELECT key_id FROM sessions WHERE id = %s AND status <> 'deleting'", (session_id,)
    ).fetchone()
    if found is None:
        raise LookupError("session not found or deleting")
    conn.execute(
        "INSERT INTO notes (turn_id, session_id, note_enc, why_null_code, model) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (turn_id) DO UPDATE SET note_enc = EXCLUDED.note_enc, why_null_code = EXCLUDED.why_null_code, "
        "model = EXCLUDED.model, created_at = now()",
        (
            turn_id,
            session_id,
            seal(keys.dek(found[0]), "notes", "note_enc", (turn_id,), note),
            why_null_code,
            model,
        ),
    )
    got = get(conn, turn_id, keys=keys)
    assert got is not None
    return got


def get(conn: psycopg.Connection, turn_id: uuid.UUID, *, keys: KeyManager) -> NoteRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} {_FROM}WHERE n.turn_id = %s", (turn_id,))
        .fetchone()
    )
    return _row(keys, r) if r else None


def list_for_session(conn: psycopg.Connection, sid: uuid.UUID, *, keys: KeyManager) -> list[NoteRow]:
    """Notes in turn order."""
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(
            f"SELECT {_COLS} {_FROM}JOIN turns t ON t.id = n.turn_id WHERE n.session_id = %s ORDER BY t.seq",
            (sid,),
        )
        .fetchall()
    )
    return [_row(keys, r) for r in rows]
