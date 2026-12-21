"""Turn routes: 202 + polling (11.5; P4-D). Stub: paths and models fixed by the P4 spine.

POST checks, before anything is stored (Q0): session exists (404) / deleting (409 session_deleting) / compacting
(409 compaction_in_progress) / turn_count >= max_turns (409 turn_cap_reached) / message > max_message_chars (422) /
document_ids not a subset of the session's documents (404) / no ready searchable document in scope (409
no_documents). Then turns.create (status running) + TurnRunner.submit -> 202 TurnAccepted.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from footnote.api.errors import ApiError
from footnote.api.schemas import Turn, TurnAccepted, TurnList, TurnStart
from footnote.types import ErrorCode

router = APIRouter(tags=["turns"])


@router.post("/sessions/{sid}/turns", response_model=TurnAccepted, status_code=202)
def start_turn(sid: uuid.UUID, body: TurnStart) -> TurnAccepted:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.get("/turns/{tid}", response_model=Turn)
def get_turn(tid: uuid.UUID) -> Turn:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.get("/sessions/{sid}/turns", response_model=TurnList)
def list_turns(sid: uuid.UUID) -> TurnList:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)
