"""GET /chunks/{doc8}:{ordinal5}: one chunk as stored, decrypted for display (11.5; P4-D).

Visibility as documents._visible: library chunks for anyone; a session upload's chunk only with ?session_id= of its
own session, else 404. A malformed id -> 400 validation_error.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query

from footnote.api.errors import ApiError
from footnote.api.routes.documents import _conn, _keys, _visible
from footnote.api.schemas import ChunkOut
from footnote.db.repos import chunks
from footnote.ingest.model import TRAIL_SEP
from footnote.types import ErrorCode

router = APIRouter(tags=["chunks"])


@router.get("/chunks/{chunk_id}", response_model=ChunkOut)
def get_chunk(chunk_id: str, session_id: Annotated[uuid.UUID | None, Query()] = None) -> ChunkOut:
    with _conn() as conn:
        try:
            row = chunks.get_by_display_id(conn, chunk_id, keys=_keys())
        except ValueError:
            from footnote.types import parse_chunk_display_id

            try:
                parse_chunk_display_id(chunk_id)
            except ValueError:
                raise ApiError(ErrorCode.VALIDATION_ERROR, status=400) from None
            raise ApiError(ErrorCode.NOT_FOUND) from None  # ambiguous prefix: never guess
        if row is None:
            raise ApiError(ErrorCode.NOT_FOUND)
        _visible(conn, row.document_id, session_id)
    return ChunkOut(
        id=row.display_id,
        document_id=row.document_id,
        ordinal=row.ordinal,
        level=row.level,  # type: ignore[arg-type]
        kind=row.kind,
        anchor=row.anchor_label or f"S. {row.printed_page or row.page_start}",
        path=row.trail.split(TRAIL_SEP) if row.trail else [],
        page=row.page_start,
        page_end=row.page_end,
        printed_page=row.printed_page,
        section=row.anchor_section,
        text=row.text,
        tokens=row.tokens,
        ref_laws=list(row.ref_laws),
        flags=list(row.flags),
    )
