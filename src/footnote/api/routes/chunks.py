"""GET /chunks/{doc8}:{ordinal5}: one chunk as stored, decrypted for display (11.5; P4-D). Stub.

Visibility as documents._visible: library chunks for anyone; a session upload's chunk only with ?session_id= of its
own session, else 404. A malformed id -> 400 validation_error.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from footnote.api.errors import ApiError
from footnote.api.schemas import ChunkOut
from footnote.types import ErrorCode

router = APIRouter(tags=["chunks"])


@router.get("/chunks/{chunk_id}", response_model=ChunkOut)
def get_chunk(chunk_id: str, session_id: Annotated[uuid.UUID | None, Query()] = None) -> ChunkOut:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)
