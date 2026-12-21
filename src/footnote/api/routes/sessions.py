"""Sessions + memory routes (11.5; P4-D).

DELETE runs db.session_delete (9.3) and drops the session's BM25 postings (evictor registered below).
PATCH to provider nvidia on a session with uploads is allowed (the UI shows the confirm step).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from fastapi.responses import Response

from footnote.api import turns_runner
from footnote.api.errors import ApiError
from footnote.api.routes.documents import _conn, _keys, _require_session
from footnote.api.schemas import Memory, SessionCreate, SessionList, SessionOut, SessionPatch
from footnote.db import session_delete
from footnote.db.repos import sessions
from footnote.settings import get_settings
from footnote.types import ErrorCode, Provider, SessionStatus

router = APIRouter(tags=["sessions"])

DEFAULT_TITLE = "Neue Sitzung"


def _evict(session_id: uuid.UUID, key_id: str) -> None:
    """Session delete step 2: drop the session's BM25 postings and cached page renders."""
    from footnote.api.routes import pages
    from footnote.retrieve import lexical

    lexical.get_store().drop_session(session_id)
    pages.drop_session_renders(session_id)


session_delete.register_evictor(_evict)


def _out(conn, row: sessions.SessionRow) -> SessionOut:
    iso = lambda d: turns_runner._iso(d)
    return SessionOut(
        id=row.id,
        title=row.title,
        provider=row.provider,
        thinking=row.thinking,
        status=row.status,
        created_at=iso(row.created_at),
        updated_at=iso(row.updated_at),
        turn_count=row.turn_count,
        document_count=sessions.document_count(conn, row.id),
    )


@router.get("/sessions", response_model=SessionList)
def list_sessions() -> SessionList:
    with _conn() as conn:
        return SessionList(sessions=[_out(conn, r) for r in sessions.list_active(conn, keys=_keys())])


@router.post("/sessions", response_model=SessionOut, status_code=201)
def create_session(body: SessionCreate) -> SessionOut:
    s = get_settings()
    with _conn() as conn:
        row = sessions.create(
            conn,
            keys=_keys(),
            title=body.title or DEFAULT_TITLE,
            provider=body.provider or Provider(s.sessions.default_provider),
            thinking=s.sessions.thinking_default if body.thinking is None else body.thinking,
        )
        return _out(conn, row)


@router.get("/sessions/{sid}", response_model=SessionOut)
def get_session(sid: uuid.UUID) -> SessionOut:
    with _conn() as conn:
        _require_session(conn, sid)
        row = sessions.get(conn, sid, keys=_keys())
        if row is None:
            raise ApiError(ErrorCode.NOT_FOUND)
        return _out(conn, row)


@router.patch("/sessions/{sid}", response_model=SessionOut)
def patch_session(sid: uuid.UUID, body: SessionPatch) -> SessionOut:
    with _conn() as conn:
        _require_session(conn, sid)
        row = sessions.update(
            conn, sid, keys=_keys(), title=body.title, provider=body.provider, thinking=body.thinking
        )
        if row is None:
            raise ApiError(ErrorCode.NOT_FOUND)
        return _out(conn, row)


@router.delete("/sessions/{sid}", status_code=204)
def delete_session(sid: uuid.UUID) -> Response:
    with _conn() as conn:
        _require_session(conn, sid)
    if not session_delete.delete_session(sid, keys=_keys()):
        raise ApiError(ErrorCode.NOT_FOUND)
    return Response(status_code=204)


@router.get("/sessions/{sid}/memory", response_model=Memory)
def get_memory(sid: uuid.UUID) -> Memory:
    with _conn() as conn:
        _require_session(conn, sid)
        return turns_runner.memory_view(conn, sid, keys=_keys(), settings=get_settings())


_ = SessionStatus
