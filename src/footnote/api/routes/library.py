"""Library routes (plan 11.5): `GET /library` (documents + status) and `GET /library/atlas` (atlas.bin). Owner: P2-C."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from footnote.api.errors import ApiError
from footnote.api.routes.documents import DocumentList, _conn, _keys, to_out
from footnote.db.repos import documents
from footnote.types import ErrorCode

router = APIRouter(tags=["library"])


@router.get("/library", response_model=DocumentList)
def list_library() -> DocumentList:
    with _conn() as conn:
        rows = documents.list_library(conn, keys=_keys())
    return DocumentList(documents=[to_out(r) for r in rows])


@router.get("/library/atlas")
def library_atlas(request: Request) -> Response:
    """The corpus map written by the last library ingest; 404 before the first one."""
    s = request.app.state.settings
    path = s.resolve(s.paths.atlas_dir) / "atlas.bin"
    if not path.is_file():
        raise ApiError(ErrorCode.NOT_FOUND)
    return Response(path.read_bytes(), media_type="application/octet-stream")
