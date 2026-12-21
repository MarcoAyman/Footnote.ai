"""turns: one question/answer exchange; question, rewrite, answer, citations, reasoning are encrypted (plan 6).

AAD pk (id); DEK = the session's key. `create` allocates `seq` by bumping `sessions.turn_count` under the
session row lock, so seq is 1, 2, 3 ... per session and unique (session_id, seq) holds.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from footnote.crypto.keys import KeyManager
from footnote.db.repos._codec import seal, seal_json, unseal, unseal_json
from footnote.db.repos._codes import check_code
from footnote.types import Provider, RefusalReason, TurnStatus, new_random_id

_COLS = (
    "t.id, t.session_id, t.seq, t.question_enc, t.rewrite_enc, t.think, t.status, t.refusal_reason, t.provider, "
    "t.model, t.fallback, t.scope_ids, t.answer_enc, t.citations_enc, t.reasoning_enc, t.prompt_tokens, "
    "t.completion_tokens, t.est_tokens, t.latency_ms, t.error_code, t.created_at"
)
_FROM = "FROM turns t JOIN sessions s ON s.id = t.session_id AND s.status <> 'deleting' "


@dataclass(frozen=True)
class TurnRow:
    id: uuid.UUID
    session_id: uuid.UUID
    seq: int
    question: str
    rewrite: str | None
    think: bool
    status: TurnStatus
    refusal_reason: RefusalReason | None
    provider: Provider
    model: str | None
    fallback: Any
    scope_ids: tuple[uuid.UUID, ...]
    answer: str | None
    citations: Any
    reasoning: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    est_tokens: int | None
    latency_ms: int | None
    error_code: str | None
    created_at: datetime


def _row(keys: KeyManager, key_id: str, r: dict[str, Any]) -> TurnRow:
    dek = keys.dek(key_id)
    pk = (r["id"],)
    return TurnRow(
        id=r["id"],
        session_id=r["session_id"],
        seq=r["seq"],
        question=unseal(dek, "turns", "question_enc", pk, r["question_enc"]) or "",
        rewrite=unseal(dek, "turns", "rewrite_enc", pk, r["rewrite_enc"]),
        think=r["think"],
        status=TurnStatus(r["status"]),
        refusal_reason=RefusalReason(r["refusal_reason"]) if r["refusal_reason"] else None,
        provider=Provider(r["provider"]),
        model=r["model"],
        fallback=r["fallback"],
        scope_ids=tuple(r["scope_ids"]),
        answer=unseal(dek, "turns", "answer_enc", pk, r["answer_enc"]),
        citations=unseal_json(dek, "turns", "citations_enc", pk, r["citations_enc"]),
        reasoning=unseal(dek, "turns", "reasoning_enc", pk, r["reasoning_enc"]),
        prompt_tokens=r["prompt_tokens"],
        completion_tokens=r["completion_tokens"],
        est_tokens=r["est_tokens"],
        latency_ms=r["latency_ms"],
        error_code=r["error_code"],
        created_at=r["created_at"],
    )


def create(
    conn: psycopg.Connection,
    *,
    keys: KeyManager,
    session_id: uuid.UUID,
    question: str,
    provider: Provider,
    think: bool = False,
    scope_ids: Iterable[uuid.UUID] = (),
    model: str | None = None,
    rewrite: str | None = None,
) -> TurnRow:
    """New running turn. LookupError if the session is missing or deleting."""
    found = conn.execute(
        "UPDATE sessions SET turn_count = turn_count + 1, updated_at = now() "
        "WHERE id = %s AND status <> 'deleting' RETURNING turn_count, key_id",
        (session_id,),
    ).fetchone()
    if found is None:
        raise LookupError("session not found or deleting")
    seq, key_id = found
    tid = new_random_id()
    dek = keys.dek(key_id)
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "INSERT INTO turns AS t (id, session_id, seq, question_enc, rewrite_enc, think, provider, model, "
            f"scope_ids) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::uuid[]) RETURNING {_COLS}",
            (
                tid,
                session_id,
                seq,
                seal(dek, "turns", "question_enc", (tid,), question),
                seal(dek, "turns", "rewrite_enc", (tid,), rewrite),
                think,
                Provider(provider).value,
                model,
                list(scope_ids),
            ),
        )
        .fetchone()
    )
    return _row(keys, key_id, r)


def get(conn: psycopg.Connection, tid: uuid.UUID, *, keys: KeyManager) -> TurnRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS}, s.key_id {_FROM}WHERE t.id = %s", (tid,))
        .fetchone()
    )
    return _row(keys, r["key_id"], r) if r else None


def list_for_session(conn: psycopg.Connection, sid: uuid.UUID, *, keys: KeyManager) -> list[TurnRow]:
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS}, s.key_id {_FROM}WHERE t.session_id = %s ORDER BY t.seq", (sid,))
        .fetchall()
    )
    return [_row(keys, r["key_id"], r) for r in rows]


def finish(
    conn: psycopg.Connection,
    tid: uuid.UUID,
    *,
    keys: KeyManager,
    status: TurnStatus,
    answer: str | None = None,
    citations: Any = None,
    reasoning: str | None = None,
    rewrite: str | None = None,
    refusal_reason: RefusalReason | None = None,
    model: str | None = None,
    fallback: Any = None,
    prompt_tokens: int | None = None,
    completion_tokens: int | None = None,
    est_tokens: int | None = None,
    latency_ms: int | None = None,
    error_code: str | None = None,
) -> bool:
    """Record the outcome. `rewrite` / `model` keep their value when None. False if missing or deleting.
    CodeError when `error_code` is not a code."""
    check_code(error_code, "turns.error_code")
    found = conn.execute(f"SELECT s.key_id {_FROM}WHERE t.id = %s FOR UPDATE OF t", (tid,)).fetchone()
    if found is None:
        return False
    dek = keys.dek(found[0])
    pk = (tid,)
    cur = conn.execute(
        "UPDATE turns SET status = %s, answer_enc = %s, citations_enc = %s, reasoning_enc = %s, "
        "rewrite_enc = COALESCE(%s, rewrite_enc), refusal_reason = %s, model = COALESCE(%s, model), "
        "fallback = %s, prompt_tokens = %s, completion_tokens = %s, est_tokens = %s, latency_ms = %s, "
        "error_code = %s WHERE id = %s",
        (
            TurnStatus(status).value,
            seal(dek, "turns", "answer_enc", pk, answer),
            seal_json(dek, "turns", "citations_enc", pk, citations),
            seal(dek, "turns", "reasoning_enc", pk, reasoning),
            seal(dek, "turns", "rewrite_enc", pk, rewrite),
            RefusalReason(refusal_reason).value if refusal_reason is not None else None,
            model,
            Jsonb(fallback) if fallback is not None else None,
            prompt_tokens,
            completion_tokens,
            est_tokens,
            latency_ms,
            error_code,
            tid,
        ),
    )
    return cur.rowcount > 0


def recover_running(conn: psycopg.Connection) -> list[uuid.UUID]:
    """Startup recovery: turns a dead process left `running` become `failed` with error_code `interrupted`."""
    rows = conn.execute(
        "UPDATE turns SET status = 'failed', error_code = 'interrupted' WHERE status = 'running' RETURNING id"
    ).fetchall()
    return [r[0] for r in rows]


def seq_of(conn: psycopg.Connection, tid: uuid.UUID) -> int | None:
    r = conn.execute("SELECT seq FROM turns WHERE id = %s", (tid,)).fetchone()
    return r[0] if r else None
