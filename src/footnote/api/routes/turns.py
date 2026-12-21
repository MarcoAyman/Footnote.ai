"""Turn routes: 202 + polling (11.5; P4-D).

POST checks, before anything is stored (Q0): session exists (404) / deleting (409 session_deleting) / compacting
(409 compaction_in_progress) / turn_count >= max_turns (409 turn_cap_reached) / message > max_message_chars (422) /
document_ids not a subset of the session's documents (404) / no ready searchable document in scope (409
no_documents). Then turns.create (status running) + TurnRunner.submit -> 202 TurnAccepted.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from footnote.api import turns_runner
from footnote.api.errors import ApiError
from footnote.api.routes.documents import _conn, _keys, _require_session
from footnote.api.schemas import Turn, TurnAccepted, TurnList, TurnStart
from footnote.db.repos import documents, sessions, turns
from footnote.settings import get_settings
from footnote.types import DocumentStatus, ErrorCode, SessionStatus, TurnStatus

router = APIRouter(tags=["turns"])


@router.post("/sessions/{sid}/turns", response_model=TurnAccepted, status_code=202)
def start_turn(sid: uuid.UUID, body: TurnStart) -> TurnAccepted:
    s = get_settings()
    keys = _keys()
    with _conn() as conn:
        _require_session(conn, sid)
        sess = sessions.get(conn, sid, keys=keys)
        if sess is None:
            raise ApiError(ErrorCode.NOT_FOUND)
        if sess.status is SessionStatus.COMPACTING:
            raise ApiError(ErrorCode.COMPACTION_IN_PROGRESS)
        if sess.turn_count >= s.sessions.max_turns:
            raise ApiError(ErrorCode.TURN_CAP_REACHED)
        if len(body.message) > s.sessions.max_message_chars:
            raise ApiError(ErrorCode.VALIDATION_ERROR)
        in_scope = documents.ids_in_scope(conn, sid)
        wanted = list(dict.fromkeys(body.document_ids)) if body.document_ids else None
        if wanted is not None and not set(wanted) <= in_scope:
            raise ApiError(ErrorCode.NOT_FOUND)
        rows = [
            r
            for r in documents.list_for_session(conn, sid, keys=keys)
            if (wanted is None or r.id in wanted) and r.status is DocumentStatus.READY and r.searchable
        ]
        if not rows:
            raise ApiError(ErrorCode.NO_DOCUMENTS)
        try:
            row = turns.create(
                conn,
                keys=keys,
                session_id=sid,
                question=body.message,
                provider=sess.provider,
                think=sess.thinking if body.thinking is None else body.thinking,
                scope_ids=wanted or (),
            )
        except LookupError:
            raise ApiError(ErrorCode.SESSION_DELETING) from None
    turns_runner.get_runner().submit(sid, row.id, row.seq)
    return TurnAccepted(id=row.id, session_id=sid, seq=row.seq, status=TurnStatus.RUNNING)


@router.get("/turns/{tid}", response_model=Turn)
def get_turn(tid: uuid.UUID) -> Turn:
    keys = _keys()
    with _conn() as conn:
        row = turns.get(conn, tid, keys=keys)
        if row is None:
            raise ApiError(ErrorCode.NOT_FOUND)
        return turns_runner.turn_view(conn, row, keys=keys, live=turns_runner.get_runner().live(tid))


@router.get("/sessions/{sid}/turns", response_model=TurnList)
def list_turns(sid: uuid.UUID) -> TurnList:
    keys = _keys()
    runner = turns_runner.get_runner()
    with _conn() as conn:
        _require_session(conn, sid)
        return TurnList(
            turns=[
                turns_runner.turn_view(conn, r, keys=keys, live=runner.live(r.id))
                for r in turns.list_for_session(conn, sid, keys=keys)
            ]
        )
