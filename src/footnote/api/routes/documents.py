"""Session document routes (plan 11.5, 4.5): upload, list, attach, detach/delete, status, trace. Owner: P2-C.

Session-scoped: a document outside the session's scope is `404 not_found`. Upload: multipart `file`, at most
`api.max_upload_bytes`, `%PDF-` head (`security.check_pdf_head`), at most `ingest.max_pages` pages; the row, the
encrypted blob and the queued job are written together -> 202.

Clear upload bytes never touch the system temp directory: Starlette spools a multipart part above 1 MB to a temp
file, so the parser's spool limit is raised to the upload cap (the guard already refuses a larger body). The bytes
stay in this process's memory until they are encrypted into the blob.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel
from starlette.formparsers import MultiPartParser

from footnote.api.errors import ApiError
from footnote.api.security import check_pdf_head
from footnote.db.repos import documents, sessions, traces
from footnote.settings import Settings, get_settings
from footnote.types import (
    DocumentScope,
    ErrorCode,
    StageEnvelope,
    StageRecord,
    StageSubject,
)

router = APIRouter(tags=["documents"])

RUN_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}_[a-z]+_[0-9a-f]{4,32}$")
_NAME_MAX = 255


class DocumentOut(BaseModel):
    id: uuid.UUID
    scope: DocumentScope
    name: str
    title: str | None
    language: str
    family: str | None
    doc_kind: str | None
    law_abbr: str | None
    stand: str | None
    court: str | None
    decided_on: str | None
    pages: int | None
    status: str
    stage: str | None
    error_code: str | None
    searchable: bool
    unsearchable_reason: str | None
    warnings: dict[str, Any]
    created_at: datetime
    # library only (from the corpus manifest); null for session uploads
    redistributable: Literal["yes", "no", "open-licence"] | None = None
    licence: str | None = None
    source_url: str | None = None


class DocumentList(BaseModel):
    documents: list[DocumentOut]


class AttachBody(BaseModel):
    document_ids: list[uuid.UUID]


def to_out(row: documents.DocumentRow) -> DocumentOut:
    return DocumentOut(
        id=row.id,
        scope=row.scope,
        name=row.name,
        title=row.title,
        language=row.language,
        family=row.family,
        doc_kind=row.doc_kind,
        law_abbr=row.law_abbr,
        stand=row.stand,
        court=row.court,
        decided_on=row.decided_on.isoformat() if row.decided_on else None,
        pages=row.pages,
        status=row.status.value,
        stage=row.stage,
        error_code=row.error_code,
        searchable=row.searchable,
        unsearchable_reason=row.unsearchable_reason,
        warnings=row.warnings,
        created_at=row.created_at,
    )


def _keys():
    from footnote.crypto.keys import get_key_manager

    return get_key_manager()


def _conn():
    from footnote.db.pool import connection

    return connection()


def _require_session(conn: Any, sid: uuid.UUID) -> str:
    """The session's key id; 409 session_deleting for a session being deleted, 404 for an unknown one."""
    key_id = sessions.key_id_for(conn, sid)
    if key_id is None:
        if sessions.is_deleting(conn, sid):
            raise ApiError(ErrorCode.SESSION_DELETING)
        raise ApiError(ErrorCode.NOT_FOUND)
    return key_id


def _visible(conn: Any, did: uuid.UUID, session_id: uuid.UUID | None) -> documents.DocumentRow:
    """The document if the caller may see it: library for anyone, an upload only with its own session id."""
    row = documents.get(conn, did, keys=_keys())
    if row is None:
        raise ApiError(ErrorCode.NOT_FOUND)
    if row.scope is DocumentScope.SESSION and (session_id is None or row.session_id != session_id):
        raise ApiError(ErrorCode.NOT_FOUND)
    return row


# --- list / attach / detach -------------------------------------------------------------------------


@router.get("/sessions/{sid}/documents", response_model=DocumentList)
def list_documents(sid: uuid.UUID) -> DocumentList:
    with _conn() as conn:
        _require_session(conn, sid)
        rows = documents.list_for_session(conn, sid, keys=_keys())
    return DocumentList(documents=[to_out(r) for r in rows])


@router.post("/sessions/{sid}/documents/attach", response_model=DocumentList)
def attach_documents(sid: uuid.UUID, body: AttachBody) -> DocumentList:
    with _conn() as conn:
        _require_session(conn, sid)
        keys = _keys()
        rows = []
        for did in dict.fromkeys(body.document_ids):
            row = documents.get(conn, did, keys=keys)
            if row is None or row.scope is not DocumentScope.LIBRARY:
                raise ApiError(ErrorCode.NOT_FOUND)
            rows.append(row)
        for row in rows:
            if not documents.attach(conn, sid, row.id):
                raise ApiError(ErrorCode.SESSION_DELETING)
    return DocumentList(documents=[to_out(r) for r in rows])


@router.delete("/sessions/{sid}/documents/{did}", status_code=204)
def remove_document(sid: uuid.UUID, did: uuid.UUID) -> Response:
    from footnote.crypto.blobs import remove_blob

    with _conn() as conn:
        _require_session(conn, sid)
        if did not in documents.ids_in_scope(conn, sid):
            raise ApiError(ErrorCode.NOT_FOUND)
        row = documents.get(conn, did, keys=_keys())
        if row is None:
            raise ApiError(ErrorCode.NOT_FOUND)
        if row.scope is DocumentScope.SESSION:
            documents.delete_upload(conn, sid, did)
            remove_blob(did)
        else:
            documents.detach(conn, sid, did)
    return Response(status_code=204)


# --- upload -----------------------------------------------------------------------------------------


def _clean_name(raw: str | None) -> str:
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    name = "".join(ch for ch in name if ch.isprintable())
    return (name or "upload.pdf")[:_NAME_MAX]


def _check_pages(data: bytes, settings: Settings) -> None:
    """413 when the PDF has more pages than ingest.max_pages. Unreadable PDFs pass: ingest fails them with a code."""
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
    except Exception:  # noqa: BLE001 - encrypted/broken files get their ingest error code later
        return
    try:
        if len(pdf) > settings.ingest.max_pages:
            raise ApiError(ErrorCode.FILE_TOO_LARGE)
    finally:
        pdf.close()


def _create_upload(sid: uuid.UUID, data: bytes, name: str) -> documents.DocumentRow:
    from footnote.crypto.blobs import remove_blob, write_blob
    from footnote.ingest import pipeline

    keys = _keys()
    written: uuid.UUID | None = None
    try:
        with _conn() as conn:
            _require_session(conn, sid)
            try:
                row = documents.insert_upload(conn, keys=keys, session_id=sid, file_bytes=data, name=name)
            except LookupError as exc:
                raise ApiError(ErrorCode.SESSION_DELETING) from exc
            write_blob(keys.dek(row.key_id), row.id, data)
            written = row.id
            pipeline.enqueue_upload(conn, row.id)
    except BaseException:
        if written is not None:
            remove_blob(written)
        raise
    return row


@router.post("/sessions/{sid}/documents", response_model=DocumentOut, status_code=202)
async def upload_document(sid: uuid.UUID, file: UploadFile, request: Request) -> DocumentOut:
    s: Settings = request.app.state.settings
    limit = s.api.max_upload_bytes
    data = await file.read(limit + 1)
    await file.close()
    if len(data) > limit:
        raise ApiError(ErrorCode.FILE_TOO_LARGE)
    check_pdf_head(data[: len(s.api.pdf_magic)], s)
    await run_in_threadpool(_check_pages, data, s)
    row = await run_in_threadpool(_create_upload, sid, data, _clean_name(file.filename))
    return to_out(row)


DEFAULT_CAP = 50 * 1024 * 1024


def keep_uploads_in_memory(settings: Settings | None = None) -> None:
    """Raise Starlette's multipart spool limit to the upload cap so no clear part reaches the system temp dir."""
    try:
        cap = (settings or get_settings()).api.max_upload_bytes
    except Exception:  # noqa: BLE001 - settings unreadable at import (no .env): fall back to the shipped cap
        cap = DEFAULT_CAP
    MultiPartParser.spool_max_size = max(MultiPartParser.spool_max_size, cap + 1)


keep_uploads_in_memory()


# --- status and trace -------------------------------------------------------------------------------


@router.get("/documents/{did}", response_model=DocumentOut)
def get_document(did: uuid.UUID, session_id: Annotated[uuid.UUID | None, Query()] = None) -> DocumentOut:
    with _conn() as conn:
        return to_out(_visible(conn, did, session_id))


def _library_trace(row: documents.DocumentRow, settings: Settings) -> list[StageRecord]:
    if not row.ingest_run_id or not RUN_ID_RE.match(row.ingest_run_id):
        return []
    base = settings.resolve(settings.paths.runs_dir) / row.ingest_run_id / "docs" / str(row.id)
    records = []
    for p in sorted(base.glob("stage[0-9].json")):
        records.append(StageRecord.model_validate(json.loads(Path(p).read_text(encoding="utf-8"))))
    return sorted(records, key=lambda r: r.index)


@router.get("/documents/{did}/trace", response_model=StageEnvelope)
def document_trace(
    did: uuid.UUID, request: Request, session_id: Annotated[uuid.UUID | None, Query()] = None
) -> StageEnvelope:
    s: Settings = request.app.state.settings
    with _conn() as conn:
        row = _visible(conn, did, session_id)
        if row.scope is DocumentScope.LIBRARY:
            stages = _library_trace(row, s)
        else:
            dek = _keys().dek(row.key_id)
            stages = [
                StageRecord.model_validate(t.payload)
                for t in traces.list_for_subject(conn, StageSubject.INGEST, did, dek=dek)
            ]
    return StageEnvelope(subject=StageSubject.INGEST, subject_id=str(did), stages=stages)
