"""documents, session_documents and pages (plan 6).

Library documents: id = uuid5(NS_FOOTNOTE, sha256), encrypted under the library key, sha256 in clear.
Uploads: id = uuid4, scope `session`, encrypted under the session's key, no clear sha256; `file_hmac` (and
`case_no_hmac`) are HMACs under the document's DEK so a database holder cannot confirm a guessed file (9.4).
`documents.key_id` is the source of truth for which DEK decrypts a document, its pages and chunks.
Documents of a session in `deleting` are hidden.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from footnote.crypto.cipher import hmac_hex
from footnote.crypto.keys import KeyManager
from footnote.db.repos import sessions
from footnote.db.repos._codec import seal, seal_json, unseal, unseal_json
from footnote.db.repos._codes import check_code, check_code_keys
from footnote.types import DocumentScope, DocumentStatus, library_document_id, new_random_id

_COLS = (
    "d.id, d.scope, d.session_id, d.key_id, d.name_enc, d.title_enc, d.file_hmac, d.sha256, d.language, "
    "d.family, d.doc_kind, d.law_abbr, d.stand, d.court, d.case_no_enc, d.case_no_hmac, d.decided_on, d.pages, "
    "d.status, d.stage, d.error_code, d.searchable, d.unsearchable_reason, d.warnings, d.ingest_run_id, "
    "d.fingerprint, d.created_at"
)
_VISIBLE = (
    "(d.session_id IS NULL OR EXISTS "
    "(SELECT 1 FROM sessions s WHERE s.id = d.session_id AND s.status <> 'deleting'))"
)


@dataclass(frozen=True)
class DocumentRow:
    id: uuid.UUID
    scope: DocumentScope
    session_id: uuid.UUID | None
    key_id: str
    name: str
    title: str | None
    file_hmac: str
    sha256: str | None
    language: str
    family: str | None
    doc_kind: str | None
    law_abbr: str | None
    stand: str | None
    court: str | None
    case_no: str | None
    case_no_hmac: str | None
    decided_on: date | None
    pages: int | None
    status: DocumentStatus
    stage: str | None
    error_code: str | None
    searchable: bool
    unsearchable_reason: str | None
    warnings: dict[str, Any]
    ingest_run_id: str | None
    fingerprint: str | None
    created_at: datetime


@dataclass(frozen=True)
class PageIn:
    page: int
    lane: str  # text | layout | ocr | skip
    text: str | None = None
    printed_page: str | None = None
    kind: str | None = None
    width: float | None = None
    height: float | None = None
    boxes: list[tuple[int, int, float, float, float, float]] | None = None
    # (start, end, x0, y0, x1, y1): page-local offsets into `text`, PDF points, top-left origin (P12)


@dataclass(frozen=True)
class PageRow:
    document_id: uuid.UUID
    page: int
    printed_page: str | None
    lane: str
    kind: str | None
    width: float | None
    height: float | None
    text: str | None
    boxes: list[tuple[int, int, float, float, float, float]] | None = None


def case_no_hmac(dek: bytes, case_no: str) -> str:
    """Lookup HMAC of a case number: whitespace collapsed, case folded, then HMAC under the DEK."""
    return hmac_hex(dek, " ".join(case_no.split()).casefold().encode("utf-8"))


def _row(keys: KeyManager, r: dict[str, Any]) -> DocumentRow:
    dek = keys.dek(r["key_id"])
    pk = (r["id"],)
    return DocumentRow(
        id=r["id"],
        scope=DocumentScope(r["scope"]),
        session_id=r["session_id"],
        key_id=r["key_id"],
        name=unseal(dek, "documents", "name_enc", pk, r["name_enc"]) or "",
        title=unseal(dek, "documents", "title_enc", pk, r["title_enc"]),
        file_hmac=r["file_hmac"],
        sha256=r["sha256"],
        language=r["language"],
        family=r["family"],
        doc_kind=r["doc_kind"],
        law_abbr=r["law_abbr"],
        stand=r["stand"],
        court=r["court"],
        case_no=unseal(dek, "documents", "case_no_enc", pk, r["case_no_enc"]),
        case_no_hmac=r["case_no_hmac"],
        decided_on=r["decided_on"],
        pages=r["pages"],
        status=DocumentStatus(r["status"]),
        stage=r["stage"],
        error_code=r["error_code"],
        searchable=r["searchable"],
        unsearchable_reason=r["unsearchable_reason"],
        warnings=r["warnings"],
        ingest_run_id=r["ingest_run_id"],
        fingerprint=r["fingerprint"],
        created_at=r["created_at"],
    )


def _insert(conn: psycopg.Connection, keys: KeyManager, values: dict[str, Any]) -> DocumentRow:
    cols = list(values)
    q = sql.SQL("INSERT INTO documents AS d ({}) VALUES ({}) RETURNING ").format(
        sql.SQL(", ").join(map(sql.Identifier, cols)), sql.SQL(", ").join(sql.Placeholder() * len(cols))
    ) + sql.SQL(_COLS)
    r = conn.cursor(row_factory=dict_row).execute(q, list(values.values())).fetchone()
    return _row(keys, r)


def insert_library(
    conn: psycopg.Connection,
    *,
    keys: KeyManager,
    file_bytes: bytes,
    name: str,
    title: str | None = None,
    language: str = "de",
    family: str | None = None,
    doc_kind: str | None = None,
    law_abbr: str | None = None,
    stand: str | None = None,
    court: str | None = None,
    case_no: str | None = None,
    decided_on: date | None = None,
    ingest_run_id: str | None = None,
) -> DocumentRow:
    """Library document: id from the file's sha256; encrypted under the library key."""
    sha = hashlib.sha256(file_bytes).hexdigest()
    did = library_document_id(sha)
    key_id = keys.ensure_library_key()
    dek = keys.dek(key_id)
    pk = (did,)
    return _insert(
        conn,
        keys,
        {
            "id": did,
            "scope": DocumentScope.LIBRARY.value,
            "key_id": key_id,
            "name_enc": seal(dek, "documents", "name_enc", pk, name),
            "title_enc": seal(dek, "documents", "title_enc", pk, title),
            "file_hmac": hmac_hex(dek, file_bytes),
            "sha256": sha,
            "language": language,
            "family": family,
            "doc_kind": doc_kind,
            "law_abbr": law_abbr,
            "stand": stand,
            "court": court,
            "case_no_enc": seal(dek, "documents", "case_no_enc", pk, case_no),
            "case_no_hmac": case_no_hmac(dek, case_no) if case_no is not None else None,
            "decided_on": decided_on,
            "ingest_run_id": ingest_run_id,
        },
    )


def insert_upload(
    conn: psycopg.Connection,
    *,
    keys: KeyManager,
    session_id: uuid.UUID,
    file_bytes: bytes,
    name: str,
    language: str = "de",
) -> DocumentRow:
    """Session upload under the session's key. LookupError if the session is missing or deleting."""
    key_id = sessions.key_id_for(conn, session_id)
    if key_id is None:
        raise LookupError("session not found or deleting")
    did = new_random_id()
    dek = keys.dek(key_id)
    return _insert(
        conn,
        keys,
        {
            "id": did,
            "scope": DocumentScope.SESSION.value,
            "session_id": session_id,
            "key_id": key_id,
            "name_enc": seal(dek, "documents", "name_enc", (did,), name),
            "file_hmac": hmac_hex(dek, file_bytes),
            "language": language,
        },
    )


def get(conn: psycopg.Connection, did: uuid.UUID, *, keys: KeyManager) -> DocumentRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} FROM documents d WHERE d.id = %s AND {_VISIBLE}", (did,))
        .fetchone()
    )
    return _row(keys, r) if r else None


def list_library(conn: psycopg.Connection, *, keys: KeyManager) -> list[DocumentRow]:
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(f"SELECT {_COLS} FROM documents d WHERE d.scope = 'library' ORDER BY d.created_at, d.id")
        .fetchall()
    )
    return [_row(keys, r) for r in rows]


def list_for_session(conn: psycopg.Connection, sid: uuid.UUID, *, keys: KeyManager) -> list[DocumentRow]:
    """Attached library documents, then the session's uploads (empty if the session is deleting)."""
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(
            f"SELECT {_COLS} FROM documents d "
            "WHERE (d.session_id = %(sid)s OR d.id IN "
            "(SELECT document_id FROM session_documents WHERE session_id = %(sid)s)) "
            "AND EXISTS (SELECT 1 FROM sessions s WHERE s.id = %(sid)s AND s.status <> 'deleting') "
            "ORDER BY (d.scope = 'session'), d.created_at, d.id",
            {"sid": sid},
        )
        .fetchall()
    )
    return [_row(keys, r) for r in rows]


def set_status(
    conn: psycopg.Connection,
    did: uuid.UUID,
    status: DocumentStatus,
    *,
    stage: str | None = None,
    error_code: str | None = None,
) -> bool:
    """Set status; `stage` only when given; `error_code` always (None clears it). CodeError if not a code."""
    check_code(error_code, "documents.error_code")
    cur = conn.execute(
        "UPDATE documents SET status = %s, stage = COALESCE(%s, stage), error_code = %s WHERE id = %s",
        (DocumentStatus(status).value, stage, error_code, did),
    )
    return cur.rowcount > 0


_META_CLEAR = (
    "language",
    "family",
    "doc_kind",
    "law_abbr",
    "stand",
    "court",
    "decided_on",
    "pages",
    "searchable",
    "unsearchable_reason",
    "ingest_run_id",
    "fingerprint",
)


def set_metadata(
    conn: psycopg.Connection,
    did: uuid.UUID,
    *,
    keys: KeyManager,
    title: str | None = None,
    case_no: str | None = None,
    warnings: dict[str, Any] | None = None,
    **clear: Any,
) -> bool:
    """Ingest results: encrypted title / case number plus clear fields (_META_CLEAR). None = unchanged."""
    unknown = set(clear) - set(_META_CLEAR)
    if unknown:
        raise TypeError(f"unknown document fields: {sorted(unknown)}")
    if warnings is not None:
        check_code_keys(warnings, "documents.warnings")
    found = conn.execute("SELECT key_id FROM documents WHERE id = %s FOR UPDATE", (did,)).fetchone()
    if found is None:
        return False
    dek = keys.dek(found[0])
    values: dict[str, Any] = {k: v for k, v in clear.items() if v is not None}
    if title is not None:
        values["title_enc"] = seal(dek, "documents", "title_enc", (did,), title)
    if case_no is not None:
        values["case_no_enc"] = seal(dek, "documents", "case_no_enc", (did,), case_no)
        values["case_no_hmac"] = case_no_hmac(dek, case_no)
    if warnings is not None:
        values["warnings"] = Jsonb(warnings)
    if not values:
        return True
    q = sql.SQL("UPDATE documents SET {} WHERE id = {}").format(
        sql.SQL(", ").join(sql.SQL("{} = {}").format(sql.Identifier(k), sql.Placeholder()) for k in values),
        sql.Placeholder(),
    )
    return conn.execute(q, [*values.values(), did]).rowcount > 0


def attach(conn: psycopg.Connection, sid: uuid.UUID, did: uuid.UUID) -> bool:
    """Attach a library document to a live session. True if attached (now or before)."""
    conn.execute(
        "INSERT INTO session_documents (session_id, document_id) "
        "SELECT s.id, d.id FROM sessions s, documents d "
        "WHERE s.id = %s AND s.status <> 'deleting' AND d.id = %s AND d.scope = 'library' "
        "ON CONFLICT DO NOTHING",
        (sid, did),
    )
    r = conn.execute(
        "SELECT 1 FROM session_documents WHERE session_id = %s AND document_id = %s", (sid, did)
    ).fetchone()
    return r is not None


def detach(conn: psycopg.Connection, sid: uuid.UUID, did: uuid.UUID) -> bool:
    cur = conn.execute("DELETE FROM session_documents WHERE session_id = %s AND document_id = %s", (sid, did))
    return cur.rowcount > 0


def ids_in_scope(conn: psycopg.Connection, sid: uuid.UUID) -> set[uuid.UUID]:
    """Attached library documents + the session's uploads (the 4.5 scope rule). Empty if deleting."""
    if sessions.key_id_for(conn, sid) is None:
        return set()
    rows = conn.execute(
        "SELECT document_id FROM session_documents WHERE session_id = %(sid)s "
        "UNION SELECT id FROM documents WHERE session_id = %(sid)s",
        {"sid": sid},
    ).fetchall()
    return {r[0] for r in rows}


def session_document_ids(conn: psycopg.Connection, sid: uuid.UUID) -> list[uuid.UUID]:
    """Uploads owned by the session, including a deleting one (session delete removes their blobs)."""
    return [r[0] for r in conn.execute("SELECT id FROM documents WHERE session_id = %s ORDER BY id", (sid,))]


# --- pages ---------------------------------------------------------------------------------------


def insert_pages(
    conn: psycopg.Connection, *, dek: bytes, document_id: uuid.UUID, pages: Iterable[PageIn]
) -> int:
    params = [
        (
            document_id,
            p.page,
            p.printed_page,
            p.lane,
            p.kind,
            p.width,
            p.height,
            seal(dek, "pages", "text_enc", (document_id, p.page), p.text),
            seal_json(dek, "pages", "boxes_enc", (document_id, p.page), p.boxes),
        )
        for p in pages
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO pages (document_id, page, printed_page, lane, kind, width, height, text_enc, boxes_enc) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            params,
        )
    return len(params)


def get_page(
    conn: psycopg.Connection, document_id: uuid.UUID, page: int, *, keys: KeyManager
) -> PageRow | None:
    r = (
        conn.cursor(row_factory=dict_row)
        .execute(
            "SELECT p.*, d.key_id FROM pages p JOIN documents d ON d.id = p.document_id "
            f"WHERE p.document_id = %s AND p.page = %s AND {_VISIBLE}",
            (document_id, page),
        )
        .fetchone()
    )
    if r is None:
        return None
    dek = keys.dek(r["key_id"])
    raw_boxes = unseal_json(dek, "pages", "boxes_enc", (document_id, page), r.get("boxes_enc"))
    return PageRow(
        document_id=r["document_id"],
        page=r["page"],
        printed_page=r["printed_page"],
        lane=r["lane"],
        kind=r["kind"],
        width=r["width"],
        height=r["height"],
        text=unseal(dek, "pages", "text_enc", (document_id, page), r["text_enc"]),
        boxes=None if raw_boxes is None else [tuple(b) for b in raw_boxes],
    )


# --- P2 additions: library replace, failures, uploads -----------------------------------------------


def delete_library(conn: psycopg.Connection, did: uuid.UUID) -> bool:
    """Delete a library document (pages, chunks and session attachments cascade). False if there was none."""
    cur = conn.execute("DELETE FROM documents WHERE id = %s AND scope = 'library'", (did,))
    return cur.rowcount > 0


def attached_sessions(conn: psycopg.Connection, did: uuid.UUID) -> list[tuple[uuid.UUID, datetime]]:
    """(session id, attached_at) of every session this library document is attached to."""
    return [
        (r[0], r[1])
        for r in conn.execute(
            "SELECT session_id, attached_at FROM session_documents WHERE document_id = %s ORDER BY session_id",
            (did,),
        )
    ]


def restore_attachments(
    conn: psycopg.Connection, did: uuid.UUID, rows: Iterable[tuple[uuid.UUID, datetime]]
) -> int:
    """Re-attach a re-ingested library document to the sessions that had it (ids survive: uuid5 of the file)."""
    n = 0
    for sid, at in rows:
        n += conn.execute(
            "INSERT INTO session_documents (session_id, document_id, attached_at) VALUES (%s, %s, %s) "
            "ON CONFLICT DO NOTHING",
            (sid, did, at),
        ).rowcount
    return n


def list_failed(conn: psycopg.Connection, *, keys: KeyManager) -> list[DocumentRow]:
    rows = (
        conn.cursor(row_factory=dict_row)
        .execute(
            f"SELECT {_COLS} FROM documents d WHERE d.status = 'failed' AND {_VISIBLE} "
            "ORDER BY d.created_at, d.id"
        )
        .fetchall()
    )
    return [_row(keys, r) for r in rows]


def delete_upload(conn: psycopg.Connection, sid: uuid.UUID, did: uuid.UUID) -> bool:
    """Delete one upload of the session (pages, chunks and jobs cascade; its ingest traces are removed here)."""
    conn.execute(
        "DELETE FROM traces WHERE subject = 'ingest' AND subject_id = %s AND session_id = %s", (did, sid)
    )
    cur = conn.execute("DELETE FROM documents WHERE id = %s AND session_id = %s", (did, sid))
    return cur.rowcount > 0
