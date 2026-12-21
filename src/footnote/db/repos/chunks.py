"""chunks: encrypted text + heading trail, clear anchors / pages / tokens, optional 1024-d embedding (plan 6).

AAD pk (document_id, ordinal); the DEK is the document's (`documents.key_id`). Display id `<doc8>:<ordinal5>`.
Vectors cross the wire as pgvector text (see _codec). Chunks of a deleting session's documents are hidden.
"""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import psycopg
from psycopg.rows import dict_row

from footnote.crypto.keys import KeyManager
from footnote.db.repos._codec import parse_vector, seal, unseal, vector_text
from footnote.types import chunk_display_id, parse_chunk_display_id

_CLEAR = (
    "level, parent_ordinal, kind, page_start, page_end, printed_page, char_start, char_end, anchor_law, "
    "anchor_section, anchor_para, anchor_sentence, anchor_rn, anchor_label, ref_laws, flags, tokens"
)
_VISIBLE = (
    "(d.session_id IS NULL OR EXISTS "
    "(SELECT 1 FROM sessions s WHERE s.id = d.session_id AND s.status <> 'deleting'))"
)


@dataclass(frozen=True)
class ChunkIn:
    ordinal: int
    level: str  # leaf | parent
    kind: str
    text: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    tokens: int
    parent_ordinal: int | None = None
    trail: str | None = None
    printed_page: str | None = None
    anchor_law: str | None = None
    anchor_section: str | None = None
    anchor_para: str | None = None
    anchor_sentence: str | None = None
    anchor_rn: str | None = None
    anchor_label: str | None = None
    ref_laws: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    embedding: Sequence[float] | np.ndarray | None = field(default=None, compare=False)


@dataclass(frozen=True)
class ChunkRow:
    document_id: uuid.UUID
    ordinal: int
    display_id: str
    level: str
    parent_ordinal: int | None
    kind: str
    text: str
    trail: str | None
    page_start: int
    page_end: int
    printed_page: str | None
    char_start: int
    char_end: int
    anchor_law: str | None
    anchor_section: str | None
    anchor_para: str | None
    anchor_sentence: str | None
    anchor_rn: str | None
    anchor_label: str | None
    ref_laws: tuple[str, ...]
    flags: tuple[str, ...]
    tokens: int
    embedding: np.ndarray | None = field(default=None, compare=False, repr=False)


def _row(dek: bytes, r: dict[str, Any]) -> ChunkRow:
    pk = (r["document_id"], r["ordinal"])
    return ChunkRow(
        document_id=r["document_id"],
        ordinal=r["ordinal"],
        display_id=chunk_display_id(r["document_id"], r["ordinal"]),
        level=r["level"],
        parent_ordinal=r["parent_ordinal"],
        kind=r["kind"],
        text=unseal(dek, "chunks", "text_enc", pk, r["text_enc"]) or "",
        trail=unseal(dek, "chunks", "trail_enc", pk, r["trail_enc"]),
        page_start=r["page_start"],
        page_end=r["page_end"],
        printed_page=r["printed_page"],
        char_start=r["char_start"],
        char_end=r["char_end"],
        anchor_law=r["anchor_law"],
        anchor_section=r["anchor_section"],
        anchor_para=r["anchor_para"],
        anchor_sentence=r["anchor_sentence"],
        anchor_rn=r["anchor_rn"],
        anchor_label=r["anchor_label"],
        ref_laws=tuple(r["ref_laws"]),
        flags=tuple(r["flags"]),
        tokens=r["tokens"],
        embedding=parse_vector(r.get("embedding_text")),
    )


def insert_many(
    conn: psycopg.Connection, *, dek: bytes, document_id: uuid.UUID, rows: Iterable[ChunkIn]
) -> int:
    params = []
    for c in rows:
        pk = (document_id, c.ordinal)
        params.append(
            (
                document_id,
                c.ordinal,
                c.level,
                c.parent_ordinal,
                c.kind,
                seal(dek, "chunks", "text_enc", pk, c.text),
                seal(dek, "chunks", "trail_enc", pk, c.trail),
                c.page_start,
                c.page_end,
                c.printed_page,
                c.char_start,
                c.char_end,
                c.anchor_law,
                c.anchor_section,
                c.anchor_para,
                c.anchor_sentence,
                c.anchor_rn,
                c.anchor_label,
                list(c.ref_laws),
                list(c.flags),
                c.tokens,
                vector_text(c.embedding),
            )
        )
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO chunks (document_id, ordinal, level, parent_ordinal, kind, text_enc, trail_enc, "
            "page_start, page_end, printed_page, char_start, char_end, anchor_law, anchor_section, anchor_para, "
            "anchor_sentence, anchor_rn, anchor_label, ref_laws, flags, tokens, embedding) VALUES "
            "(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::text[], %s::text[], "
            "%s, %s::vector)",
            params,
        )
    return len(params)


def set_embeddings(
    conn: psycopg.Connection, document_id: uuid.UUID, vectors: Mapping[int, Sequence[float] | np.ndarray]
) -> int:
    """Write leaf embeddings by ordinal (the P2 embed stage)."""
    params = [(vector_text(v), document_id, o) for o, v in vectors.items()]
    with conn.cursor() as cur:
        cur.executemany(
            "UPDATE chunks SET embedding = %s::vector WHERE document_id = %s AND ordinal = %s", params
        )
    return len(params)


def _select(with_embedding: bool) -> str:
    emb = ", c.embedding::text AS embedding_text" if with_embedding else ""
    cols = ", ".join(f"c.{c.strip()}" for c in _CLEAR.split(","))
    return f"SELECT c.document_id, c.ordinal, c.text_enc, c.trail_enc, {cols}{emb}, d.key_id FROM chunks c "


def get_by_display_id(
    conn: psycopg.Connection,
    display_id: str,
    *,
    keys: KeyManager,
    scope: Collection[uuid.UUID] | None = None,
) -> ChunkRow | None:
    """Resolve `<doc8>:<ordinal5>`, optionally only within `scope` document ids.

    ValueError for a malformed id or when the 8-char prefix matches chunks of more than one document.
    """
    doc8, ordinal = parse_chunk_display_id(display_id)
    q = (
        _select(True) + "JOIN documents d ON d.id = c.document_id "
        f"WHERE c.ordinal = %s AND c.document_id BETWEEN %s::uuid AND %s::uuid AND {_VISIBLE}"
    )
    params: list[Any] = [
        ordinal,
        f"{doc8}-0000-0000-0000-000000000000",
        f"{doc8}-ffff-ffff-ffff-ffffffffffff",
    ]
    if scope is not None:
        q += " AND c.document_id = ANY(%s::uuid[])"
        params.append(list(scope))
    rows = conn.cursor(row_factory=dict_row).execute(q + " LIMIT 2", params).fetchall()
    if not rows:
        return None
    if len(rows) > 1:
        raise ValueError("display id is ambiguous; pass a scope")
    return _row(keys.dek(rows[0]["key_id"]), rows[0])


def list_for_document(
    conn: psycopg.Connection,
    document_id: uuid.UUID,
    *,
    keys: KeyManager,
    level: str | None = None,
    with_embedding: bool = False,
) -> list[ChunkRow]:
    q = (
        _select(with_embedding)
        + f"JOIN documents d ON d.id = c.document_id WHERE c.document_id = %s AND {_VISIBLE}"
    )
    params: list[Any] = [document_id]
    if level is not None:
        q += " AND c.level = %s"
        params.append(level)
    rows = conn.cursor(row_factory=dict_row).execute(q + " ORDER BY c.ordinal", params).fetchall()
    if not rows:
        return []
    dek = keys.dek(rows[0]["key_id"])
    return [_row(dek, r) for r in rows]
