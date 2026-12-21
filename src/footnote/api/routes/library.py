"""Library routes (plan 11.5): `GET /library` (documents + status) and `GET /library/atlas` (atlas.bin). Owner: P2-C."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from footnote.api.errors import ApiError
from footnote.api.routes.documents import DocumentList, _conn, _keys, to_out
from footnote.db.repos import documents
from footnote.ingest.library import _read_csv
from footnote.settings import get_settings
from footnote.types import ErrorCode

router = APIRouter(tags=["library"])


def _manifest_terms() -> dict[str, dict[str, str]]:
    """file name -> licence fields of the corpus manifest (the documents table does not store them)."""
    s = get_settings()
    path = s.resolve(s.paths.manifest_path)
    if not path.is_file():
        return {}
    return {r["file"]: r for r in _read_csv(path)}


@router.get("/library", response_model=DocumentList)
def list_library() -> DocumentList:
    with _conn() as conn:
        rows = documents.list_library(conn, keys=_keys())
    terms = _manifest_terms()
    out = []
    for r in rows:
        d = to_out(r)
        m = terms.get(r.name)
        if m is not None:
            red = m.get("redistributable") or None
            d.redistributable = red if red in ("yes", "no", "open-licence") else None  # type: ignore[assignment]
            d.licence = m.get("licence") or None
            d.source_url = m.get("source_url") or None
        out.append(d)
    return DocumentList(documents=out)


@router.get("/library/atlas")
def library_atlas(request: Request) -> Response:
    """The corpus map written by the last library ingest; 404 before the first one."""
    s = request.app.state.settings
    path = s.resolve(s.paths.atlas_dir) / "atlas.bin"
    if not path.is_file():
        raise ApiError(ErrorCode.NOT_FOUND)
    return Response(path.read_bytes(), media_type="application/octet-stream")
