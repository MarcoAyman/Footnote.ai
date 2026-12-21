"""traces: one row per stage of a turn or an ingest (plan 5, 6). AAD pk (id), id uuid4 made in Python (S4).

`summary` is clear jsonb and must hold codes, counts and timings only (every key a code: CodeError otherwise,
migration 003 CHECK); everything else goes in the encrypted `payload`. The caller passes the DEK: the session's for turns and uploads, the library key for library ingest.

`session_id` is derived in the INSERT from the subject (`turns.session_id` for a turn, `documents.session_id` for
an ingest) so the session-delete cascade (9.3) always reaches it; the caller's value is used only when the
subject has no session (library ingest, or a subject id that is not a row).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from footnote.db.repos._codec import seal_json, unseal_json
from footnote.db.repos._codes import check_code_keys
from footnote.types import StageStatus, StageSubject, new_random_id

_COLS = "id, session_id, subject, subject_id, stage, name, status, ms, summary, payload_enc"
_SUBJECTS = (StageSubject.TURN.value, StageSubject.INGEST.value)


@dataclass(frozen=True)
class TraceRow:
    id: uuid.UUID
    session_id: uuid.UUID | None
    subject: StageSubject
    subject_id: uuid.UUID
    stage: int
    name: str
    status: StageStatus
    ms: int
    summary: dict[str, Any]
    payload: Any


def _row(dek: bytes, r: dict[str, Any]) -> TraceRow:
    return TraceRow(
        id=r["id"],
        session_id=r["session_id"],
        subject=StageSubject(r["subject"]),
        subject_id=r["subject_id"],
        stage=r["stage"],
        name=r["name"],
        status=StageStatus(r["status"]),
        ms=r["ms"],
        summary=r["summary"],
        payload=unseal_json(dek, "traces", "payload_enc", (r["id"],), r["payload_enc"]),
    )


def insert(
    conn: psycopg.Connection,
    *,
    dek: bytes,
    subject: StageSubject | str,
    subject_id: uuid.UUID,
    stage: int,
    name: str,
    status: StageStatus | str,
    ms: int = 0,
    summary: dict[str, Any] | None = None,
    payload: Any = None,
    session_id: uuid.UUID | None = None,
) -> TraceRow:
    subj = StageSubject(subject).value
    if subj not in _SUBJECTS:
        raise ValueError("trace subject must be turn or ingest")
    check_code_keys(summary or {}, "traces.summary")
    tid = new_random_id()
    subject_session = (
        "(SELECT session_id FROM turns WHERE id = %(sid)s)"
        if subj == StageSubject.TURN.value
        else "(SELECT session_id FROM documents WHERE id = %(sid)s)"
    )
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "INSERT INTO traces (id, session_id, subject, subject_id, stage, name, status, ms, summary, payload_enc) "
            f"VALUES (%(id)s, COALESCE({subject_session}, %(given)s), %(subject)s, %(sid)s, %(stage)s, %(name)s, "
            f"%(status)s, %(ms)s, %(summary)s, %(payload)s) RETURNING {_COLS}",
            {
                "id": tid,
                "given": session_id,
                "subject": subj,
                "sid": subject_id,
                "stage": stage,
                "name": name,
                "status": StageStatus(status).value,
                "ms": ms,
                "summary": Jsonb(summary or {}),
                "payload": seal_json(dek, "traces", "payload_enc", (tid,), payload),
            },
        )
        .fetchone()
    )
    return _row(dek, r)


def get(conn: psycopg.Connection, trace_id: uuid.UUID, *, dek: bytes) -> TraceRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} FROM traces WHERE id = %s", (trace_id,))
        .fetchone()
    )
    return _row(dek, r) if r else None


def list_for_subject(
    conn: psycopg.Connection, subject: StageSubject | str, subject_id: uuid.UUID, *, dek: bytes
) -> list[TraceRow]:
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(
            f"SELECT {_COLS} FROM traces WHERE subject = %s AND subject_id = %s ORDER BY stage, id",
            (StageSubject(subject).value, subject_id),
        )
        .fetchall()
    )
    return [_row(dek, r) for r in rows]
