"""Page image + page meta (11.5; P4-D).

The .webp is rendered from the PDF (library: corpus file; upload: decrypted blob in memory) with pypdfium2 at a fixed
scale, cached in RAM only. Meta boxes: `?turn=<tid>&cite=<citation n>` returns that citation's boxes on this page.
"""

from __future__ import annotations

import io
import threading
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import Response

from footnote.api.errors import ApiError
from footnote.api.routes.documents import _conn, _keys, _visible
from footnote.api.schemas import PageBox, PageMeta
from footnote.db.repos import documents, turns
from footnote.settings import get_settings
from footnote.types import DocumentScope, ErrorCode

router = APIRouter(tags=["pages"])

RENDER_SCALE = 1.5
DEFAULT_SIZE = (595.0, 842.0)
_CACHE_MAX = 64
_cache: dict[tuple[uuid.UUID, int], bytes] = {}
_owner: dict[tuple[uuid.UUID, int], uuid.UUID] = {}  # cache key -> session (uploads only)
_lock = threading.Lock()


def drop_session_renders(session_id: uuid.UUID) -> None:
    """Session delete: forget every cached render of that session's uploads."""
    with _lock:
        for k in [k for k, sid in _owner.items() if sid == session_id]:
            _cache.pop(k, None)
            _owner.pop(k, None)


def _library_file(name: str) -> Path | None:
    s = get_settings()
    for root in (s.resolve(s.paths.corpus_dir), s.resolve(s.paths.data_dir) / "samples"):
        if root.is_dir():
            hit = next(root.rglob(name), None)
            if hit is not None and hit.is_file():
                return hit
    return None


def _pdf_bytes(conn, row: documents.DocumentRow) -> bytes:
    if row.scope is DocumentScope.SESSION:
        from footnote.crypto.blobs import read_blob

        return read_blob(_keys().dek(row.key_id), row.id)
    path = _library_file(row.name)
    if path is None:
        raise ApiError(ErrorCode.NOT_FOUND)
    return path.read_bytes()


def _render(data: bytes, n: int) -> bytes:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        if not 1 <= n <= len(pdf):
            raise ApiError(ErrorCode.NOT_FOUND)
        img = pdf[n - 1].render(scale=RENDER_SCALE).to_pil()
        buf = io.BytesIO()
        img.save(buf, format="WEBP", quality=80)
        return buf.getvalue()
    finally:
        pdf.close()


@router.get("/documents/{did}/pages/{n}.webp")
def page_image(did: uuid.UUID, n: int, session_id: Annotated[uuid.UUID | None, Query()] = None) -> Response:
    with _conn() as conn:
        row = _visible(conn, did, session_id)
        key = (did, n)
        with _lock:
            hit = _cache.get(key)
        if hit is None:
            hit = _render(_pdf_bytes(conn, row), n)
            with _lock:
                if len(_cache) >= _CACHE_MAX:
                    old = next(iter(_cache))
                    _cache.pop(old, None)
                    _owner.pop(old, None)
                _cache[key] = hit
                if row.scope is DocumentScope.SESSION and row.session_id is not None:
                    _owner[key] = row.session_id
    return Response(content=hit, media_type="image/webp")


@router.get("/documents/{did}/pages/{n}/meta", response_model=PageMeta)
def page_meta(
    did: uuid.UUID,
    n: int,
    session_id: Annotated[uuid.UUID | None, Query()] = None,
    turn: Annotated[uuid.UUID | None, Query()] = None,
    cite: Annotated[int | None, Query()] = None,
) -> PageMeta:
    keys = _keys()
    with _conn() as conn:
        _visible(conn, did, session_id)
        page = documents.get_page(conn, did, n, keys=keys)
        if page is None:
            raise ApiError(ErrorCode.NOT_FOUND)
        boxes: list[PageBox] = []
        precision = "page"
        if turn is not None and cite is not None:
            trow = turns.get(conn, turn, keys=keys)
            if trow is None or session_id is None or trow.session_id != session_id:
                raise ApiError(ErrorCode.NOT_FOUND)
            for c in trow.citations or []:
                if (
                    isinstance(c, dict)
                    and c.get("n") == cite
                    and str(c.get("document_id")) == str(did)
                    and c.get("page") == n
                ):
                    precision = c.get("box_precision", "page")
                    boxes = [PageBox(chunk_id=c.get("chunk_id"), **b) for b in c.get("boxes", [])]
    w, h = page.width or DEFAULT_SIZE[0], page.height or DEFAULT_SIZE[1]
    return PageMeta(
        document_id=did,
        page=n,
        printed_page=page.printed_page,
        width=w,
        height=h,
        boxes=boxes,
        box_precision=precision,  # type: ignore[arg-type]
    )
