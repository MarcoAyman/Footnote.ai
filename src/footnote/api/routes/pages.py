"""Page image + page meta (11.5; P4-D). Stub: paths and models fixed by the P4 spine.

The .webp is rendered from the PDF (library: corpus file; upload: decrypted blob in memory) with pypdfium2 at a fixed
scale, cached in RAM only. Meta boxes: `?turn=<tid>&cite=<citation n>` returns that citation's boxes on this page.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response

from footnote.api.errors import ApiError
from footnote.api.schemas import PageMeta
from footnote.types import ErrorCode

router = APIRouter(tags=["pages"])


@router.get("/documents/{did}/pages/{n}.webp")
def page_image(did: uuid.UUID, n: int, session_id: Annotated[uuid.UUID | None, Query()] = None) -> Response:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)


@router.get("/documents/{did}/pages/{n}/meta", response_model=PageMeta)
def page_meta(
    did: uuid.UUID,
    n: int,
    session_id: Annotated[uuid.UUID | None, Query()] = None,
    turn: Annotated[uuid.UUID | None, Query()] = None,
    cite: Annotated[int | None, Query()] = None,
) -> PageMeta:
    raise ApiError(ErrorCode.NOT_FOUND)  # not built yet (P4-D)
