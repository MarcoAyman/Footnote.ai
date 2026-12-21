"""I8 encrypt + store: one document atomically (documents, pages, chunks), fingerprint (9.4). Owner: P2-C.

One transaction per document. Library: any earlier row with the same id is replaced (session attachments are
restored). Upload: the row the route created is filled in. Unsearchable documents (B29, C08, C20) are stored
`ready, searchable = false` with a page count only. A rollback is `store_failed` and leaves no partial rows; a
document whose session was deleted meanwhile is `cancelled`.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import date
from typing import Any

from footnote.ingest import model as m
from footnote.runs.fingerprint import ChunkPrint, index_fingerprint, upload_fingerprint
from footnote.runs.stage import StageTimer
from footnote.settings import Settings
from footnote.types import DocumentScope, DocumentStatus, StageStatus

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def chunk_print(
    document_id: uuid.UUID | str,
    ordinal: int,
    text: str,
    anchors: dict[str, str | None],
    page_start: int,
    page_end: int,
    char_start: int,
    char_end: int,
    tokens: int,
) -> ChunkPrint:
    """The per-chunk tuple of the index fingerprint (9.4); shared by the writer and the DB re-reader."""
    from footnote.types import chunk_display_id

    return ChunkPrint(
        document_id=str(document_id),
        ordinal=ordinal,
        display_id=chunk_display_id(document_id, ordinal),
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        anchors=anchors,
        page_start=page_start,
        page_end=page_end,
        char_start=char_start,
        char_end=char_end,
        tokens=tokens,
    )


def _anchor_dict(a: m.Anchors) -> dict[str, str | None]:
    return {
        "law": a.law,
        "section": a.section,
        "para": a.para,
        "sentence": a.sentence,
        "rn": a.rn,
        "label": a.label,
    }


def _date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _pdf_pages(pdf: bytes) -> int:
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf)
    try:
        return len(doc)
    finally:
        doc.close()


def _doc_warnings(conn: Any, ctx: m.DocContext, unsearchable: bool) -> dict[str, int]:
    """Warning counts from the stage notes already written for this document (files or traces)."""
    notes: list[str] = []
    if ctx.run_dir is not None:
        import json

        for p in sorted((ctx.run_dir / "docs" / ctx.source.document_id).glob("stage[0-9].json")):
            if p.name == "stage8.json":
                continue
            notes.extend(json.loads(p.read_text(encoding="utf-8")).get("notes", []))
    else:
        for (summary,) in conn.execute(
            "SELECT summary FROM traces WHERE subject = 'ingest' AND subject_id = %s ORDER BY stage",
            (uuid.UUID(ctx.source.document_id),),
        ):
            notes.extend(summary.get("notes", []))
    counts = m.warning_counts(notes)
    if unsearchable:
        counts[m.IngestWarning.NOT_SEARCHABLE.value] = 1
    return dict(sorted(counts.items()))


def store(
    ctx: m.DocContext,
    rec: StageTimer,
    tree: m.TreeResult | None,
    meta: m.MetadataResult | None,
    emb: m.EmbedResult | None,
) -> m.StoreResult:
    """One transaction: library rows replace any earlier rows of the same id; rollback -> IngestFailure(store_failed)
    and no partial rows. tree/meta/emb are None for `searchable = false` documents (row only, `ready`)."""
    from footnote.crypto.keys import get_key_manager
    from footnote.db.pool import connection

    src = ctx.source
    searchable = src.searchable and tree is not None and meta is not None and emb is not None
    rec.input = {"searchable": searchable, "scope": src.scope}
    try:
        with connection() as conn:
            result, detail = _write(conn, get_key_manager(), ctx, tree, meta, emb, searchable)
    except m.IngestFailure:
        raise
    except Exception as exc:  # noqa: BLE001 - nothing of the message may leave: type name via the timer
        rec.notes.append(f"exception:{type(exc).__name__}")
        raise m.IngestFailure(m.IngestError.STORE_FAILED) from None
    rec.output = {
        "pages": result.pages,
        "leaves": result.leaves,
        "parents": result.parents,
        "searchable": result.searchable,
    }
    if not searchable:
        rec.status = StageStatus.WARN
        rec.notes.append(m.IngestWarning.NOT_SEARCHABLE.value)
    rec.detail = detail.model_dump(mode="json")
    return result


def _write(
    conn: Any,
    keys: Any,
    ctx: m.DocContext,
    tree: m.TreeResult | None,
    meta: m.MetadataResult | None,
    emb: m.EmbedResult | None,
    searchable: bool,
) -> tuple[m.StoreResult, m.StoreDetail]:
    from footnote.db.repos import chunks as chunk_repo
    from footnote.db.repos import documents as doc_repo

    src = ctx.source
    did = uuid.UUID(src.document_id)
    run_id = ctx.run_dir.name if ctx.run_dir is not None else None
    reason = None if searchable else (src.unsearchable_reason.value if src.unsearchable_reason else None)

    if src.scope == DocumentScope.LIBRARY.value:
        attached = doc_repo.attached_sessions(conn, did)
        doc_repo.delete_library(conn, did)
        d = meta.meta if meta is not None else None
        row = doc_repo.insert_library(
            conn,
            keys=keys,
            file_bytes=ctx.pdf,
            name=src.name,
            title=(d.title if d and d.title else src.title),
            language=(d.language if d else src.language),
            family=(d.family.value if d and d.family else (src.family.value if src.family else None)),
            doc_kind=d.doc_kind if d else None,
            law_abbr=d.law_abbr if d else None,
            stand=d.stand if d else None,
            court=d.court if d else None,
            case_no=d.case_no if d else None,
            decided_on=_date(d.decided_on) if d else None,
            ingest_run_id=run_id,
        )
        if row.id != did:  # the pipeline hashed other bytes than it read: a bug, never silently re-keyed
            raise RuntimeError("document id mismatch")
        doc_repo.restore_attachments(conn, did, attached)
        dek = keys.dek(row.key_id)
    else:
        found = conn.execute(
            "SELECT d.key_id, s.status FROM documents d JOIN sessions s ON s.id = d.session_id "
            "WHERE d.id = %s FOR UPDATE OF d",
            (did,),
        ).fetchone()
        if found is None or found[1] == "deleting":
            raise m.IngestFailure(m.IngestError.CANCELLED)
        dek = keys.dek(found[0])
        conn.execute("DELETE FROM chunks WHERE document_id = %s", (did,))  # a retried job starts clean
        conn.execute("DELETE FROM pages WHERE document_id = %s", (did,))
        doc_repo.set_metadata(
            conn,
            did,
            keys=keys,
            title=meta.meta.title if meta else None,
            case_no=meta.meta.case_no if meta else None,
            language=meta.meta.language if meta else None,
            family=meta.meta.family.value if meta and meta.meta.family else None,
            doc_kind=meta.meta.doc_kind if meta else None,
            law_abbr=meta.meta.law_abbr if meta else None,
            stand=meta.meta.stand if meta else None,
            court=meta.meta.court if meta else None,
            decided_on=_date(meta.meta.decided_on) if meta else None,
        )

    n_pages = n_leaf = n_parent = 0
    fingerprint: str | None = None
    if searchable:
        assert tree is not None and meta is not None and emb is not None
        doc = tree.doc
        pages = [
            doc_repo.PageIn(
                page=sp.page,
                lane=sp.lane.value,
                text=doc.text[sp.char_start : sp.char_end],
                printed_page=sp.printed_page,
                width=sp.width,
                height=sp.height,
                boxes=list(sp.words) or None,
            )
            for sp in doc.page_map.spans
        ]
        n_pages = doc_repo.insert_pages(conn, dek=dek, document_id=did, pages=pages)
        vec = {o: emb.vectors[i] for i, o in enumerate(emb.ordinals)}
        rows: list[chunk_repo.ChunkIn] = []
        prints: list[ChunkPrint] = []
        for c in meta.chunks:
            a = c.anchors
            rows.append(
                chunk_repo.ChunkIn(
                    ordinal=c.ordinal,
                    level=c.level,
                    kind=c.kind.value,
                    text=c.text,
                    page_start=c.page_start,
                    page_end=c.page_end,
                    char_start=c.char_start,
                    char_end=c.char_end,
                    tokens=c.tokens,
                    parent_ordinal=c.parent_ordinal,
                    trail=c.header() or None,
                    printed_page=c.printed_page,
                    anchor_law=a.law,
                    anchor_section=a.section,
                    anchor_para=a.para,
                    anchor_sentence=a.sentence,
                    anchor_rn=a.rn,
                    anchor_label=a.label,
                    ref_laws=tuple(c.ref_laws),
                    flags=tuple(c.flags),
                    embedding=vec.get(c.ordinal) if c.level == "leaf" else None,
                )
            )
            prints.append(
                chunk_print(
                    did,
                    c.ordinal,
                    c.text,
                    _anchor_dict(a),
                    c.page_start,
                    c.page_end,
                    c.char_start,
                    c.char_end,
                    c.tokens,
                )
            )
        chunk_repo.insert_many(conn, dek=dek, document_id=did, rows=rows)
        n_leaf = sum(r.level == "leaf" for r in rows)
        n_parent = len(rows) - n_leaf
        digest = emb.digest
        fingerprint = (
            index_fingerprint(prints, digest)
            if src.scope == DocumentScope.LIBRARY.value
            else upload_fingerprint(dek, prints, digest)
        )
    else:
        n_pages = _pdf_pages(ctx.pdf)

    warnings = _doc_warnings(conn, ctx, not searchable)
    doc_repo.set_metadata(
        conn,
        did,
        keys=keys,
        warnings=warnings,
        pages=(meta.meta.pages or n_pages) if meta is not None else n_pages,
        searchable=searchable,
        unsearchable_reason=reason,
        ingest_run_id=run_id,
        fingerprint=fingerprint,
    )
    doc_repo.set_status(conn, did, DocumentStatus.READY, stage="store", error_code=None)
    result = m.StoreResult(
        document_id=src.document_id,
        status="ready",
        searchable=searchable,
        pages=n_pages,
        leaves=n_leaf,
        parents=n_parent,
        fingerprint=fingerprint,
    )
    detail = m.StoreDetail(
        document_id=src.document_id,
        status="ready",
        searchable=searchable,
        unsearchable_reason=reason,
        pages=n_pages,
        leaves=n_leaf,
        parents=n_parent,
        fingerprint=fingerprint,
        warnings=warnings,
    )
    return result, detail


def is_stored(document_id: str, fingerprint: str | None, settings: Settings) -> bool:
    """Resume check for a library document: its row is `ready` with this fingerprint (else the store reruns)."""
    from footnote.db.pool import connection

    try:
        with connection() as conn:
            r = conn.execute(
                "SELECT status, fingerprint, searchable, "
                "(SELECT count(*) FROM chunks c WHERE c.document_id = d.id) "
                "FROM documents d WHERE d.id = %s",
                (uuid.UUID(document_id),),
            ).fetchone()
    except Exception:  # noqa: BLE001 - DB down: not stored, the stage reruns and reports its own failure
        return False
    if r is None or r[0] != DocumentStatus.READY.value or r[1] != fingerprint:
        return False
    return (r[3] > 0) if r[2] else True


def library_fingerprint(settings: Settings) -> str | None:
    """Index fingerprint (9.4) over every ready library chunk + the embedder digest; written to the run manifest
    and the `runs` row at the end of `ingest library`. None when the library holds no chunk."""
    from footnote.crypto.keys import get_key_manager
    from footnote.db.pool import connection
    from footnote.db.repos import chunks as chunk_repo
    from footnote.db.repos import documents as doc_repo

    keys = get_key_manager()
    prints: list[ChunkPrint] = []
    with connection() as conn:
        for d in doc_repo.list_library(conn, keys=keys):
            if d.status is not DocumentStatus.READY or not d.searchable:
                continue
            for c in chunk_repo.list_for_document(conn, d.id, keys=keys):
                prints.append(
                    chunk_print(
                        d.id,
                        c.ordinal,
                        c.text,
                        {
                            "law": c.anchor_law,
                            "section": c.anchor_section,
                            "para": c.anchor_para,
                            "sentence": c.anchor_sentence,
                            "rn": c.anchor_rn,
                            "label": c.anchor_label,
                        },
                        c.page_start,
                        c.page_end,
                        c.char_start,
                        c.char_end,
                        c.tokens,
                    )
                )
    if not prints:
        return None
    return index_fingerprint(prints, settings.embedding.digest)
