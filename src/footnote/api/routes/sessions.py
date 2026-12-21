"""Sessions + memory routes (11.5; P4-D). Stub: paths and models fixed by the P4 spine.

DELETE runs db.session_delete (9.3) and drops the session's BM25 postings (lexical.get_store().drop_session).
PATCH to provider nvidia on a session with uploads is allowed (the UI shows the confirm step).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from fastapi.responses import Response

from footnote.api.errors import ApiError
from footnote.api.schemas import Memory, SessionCreate, SessionList, SessionOut, SessionPatch
from footnote.types import ErrorCode

router = APIRouter(tags=["sessions"])


@router.get("/sessions", response_model=SessionList)
def list_sessions() -> SessionList:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.post("/sessions", response_model=SessionOut, status_code=201)
def create_session(body: SessionCreate) -> SessionOut:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.get("/sessions/{sid}", response_model=SessionOut)
def get_session(sid: uuid.UUID) -> SessionOut:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.patch("/sessions/{sid}", response_model=SessionOut)
def patch_session(sid: uuid.UUID, body: SessionPatch) -> SessionOut:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.delete("/sessions/{sid}", status_code=204)
def delete_session(sid: uuid.UUID) -> Response:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.get("/sessions/{sid}/memory", response_model=Memory)
def get_memory(sid: uuid.UUID) -> Memory:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)
