"""Q5 select: spend the context budget on blocks [S1]..[Sn] (P4-A).

Walk the fused leaves in rank order. A leaf's block is its parent (the §, capped and windowed at <= 900 tokens by
ingest) when the parent fits the remaining budget and does not overlap a block already taken, else the leaf itself.
A leaf that sits inside an earlier block joins that block instead of opening a new one. Block cost =
count_tokens(passage header + newline + text), the header rendered with prompts/answer.yaml `passage_header`.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from footnote.db.repos import chunks as chunks_repo
from footnote.db.repos import documents as documents_repo
from footnote.db.repos.chunks import ChunkRow
from footnote.retrieve.model import FusedHit, Passage, QueryCode, QueryFailure, SkippedBlock
from footnote.settings import Settings, get_settings
from footnote.types import ErrorCode

DEFAULT_HEADER = "[{label}] {title} | {anchor} | page {pages}"
_HEADER: dict[tuple[str, float], str] = {}
_LOCK = threading.Lock()


@dataclass
class Selection:
    passages: list[Passage]
    skipped: list[SkippedBlock] = field(default_factory=list)
    used_tokens: int = 0


def passage_header_template(settings: Settings | None = None) -> str:
    """`passage_header` from prompts/answer.yaml (cached per mtime); the default when settings cannot load."""
    try:
        s = settings or get_settings()
        path = Path(s.resolve(s.paths.prompts_dir)) / "answer.yaml"
        key = (str(path), path.stat().st_mtime)
    except Exception:  # noqa: BLE001 - settings unavailable (unit tests): use the shipped template
        return DEFAULT_HEADER
    with _LOCK:
        hit = _HEADER.get(key)
    if hit is None:
        hit = str(yaml.safe_load(path.read_text(encoding="utf-8")).get("passage_header", DEFAULT_HEADER))
        with _LOCK:
            _HEADER.clear()
            _HEADER[key] = hit
    return hit


def anchor_text(anchor_label: str | None, printed_page: str | None, page_start: int) -> str:
    """The block's anchor as the header shows it: chunks.anchor_label, else "S. <printed page or page>"."""
    return anchor_label or f"S. {printed_page or page_start}"


def pages_text(page_start: int, page_end: int) -> str:
    return str(page_start) if page_end == page_start else f"{page_start}-{page_end}"


def render_header(template: str, *, label: str, title: str, anchor: str, pages: str) -> str:
    return template.format(label=label, title=title, anchor=anchor, pages=pages)


@dataclass
class _Block:
    row: ChunkRow
    level: str
    leaf_ids: list[str]
    fused_rank: int
    tokens: int
    anchor_label: str | None
    score: float
    anchor_section: str | None

    def contains(self, leaf: ChunkRow) -> bool:
        return (
            self.row.document_id == leaf.document_id
            and self.row.char_start <= leaf.char_start
            and leaf.char_end <= self.row.char_end
        )

    def overlaps(self, other: ChunkRow) -> bool:
        return (
            self.row.document_id == other.document_id
            and self.row.char_start < other.char_end
            and other.char_start < self.row.char_end
        )


def select(
    conn: Any,
    fused: Sequence[FusedHit],
    *,
    budget_tokens: int,
    max_passages: int,
    keys: Any,
    count_tokens: Callable[[str], int],
    parent_cap_tokens: int = 900,
    header_template: str | None = None,
) -> Selection:
    """Walk fused hits in rank order. Block = the leaf's parent (capped, windowed, <= 900 tokens) when it fits the
    remaining budget, else the leaf; a leaf already inside an earlier block joins it (`same_block`). Block cost =
    count_tokens(passage header + text). Stop at `max_passages`. Labels S1.. in block order. Not even the first
    block fits (leaf included) -> raise QueryFailure(window_overflow). Chunk text is decrypted here (chunks repo)."""
    if not fused:
        return Selection(passages=[])
    template = header_template or passage_header_template()
    leaves = chunks_repo.get_many(conn, [(h.document_id, h.ordinal) for h in fused], keys=keys)
    parent_refs = sorted(
        {(r.document_id, r.parent_ordinal) for r in leaves.values() if r.parent_ordinal is not None},
        key=lambda x: (str(x[0]), x[1]),
    )
    parents = chunks_repo.get_many(conn, [(d, o) for d, o in parent_refs if o is not None], keys=keys)
    docs: dict[uuid.UUID, tuple[str, str | None]] = {}

    def doc_names(did: uuid.UUID) -> tuple[str, str | None]:
        if did not in docs:
            row = documents_repo.get(conn, did, keys=keys)
            docs[did] = (row.name, row.title) if row else ("", None)
        return docs[did]

    def cost(row: ChunkRow, label: str, anchor_label: str | None) -> int:
        file, title = doc_names(row.document_id)
        header = render_header(
            template,
            label=label,
            title=title or file,
            anchor=anchor_text(anchor_label, row.printed_page, row.page_start),
            pages=pages_text(row.page_start, row.page_end),
        )
        return count_tokens(header + "\n" + row.text)

    blocks: list[_Block] = []
    skipped: list[SkippedBlock] = []
    used = 0
    for hit in fused:
        leaf = leaves.get((hit.document_id, hit.ordinal))
        if leaf is None:  # deleted between search and select
            continue
        home = next((b for b in blocks if b.contains(leaf)), None)
        if home is not None:
            home.leaf_ids.append(hit.chunk_id)
            skipped.append(SkippedBlock(chunk_id=hit.chunk_id, code=QueryCode.SAME_BLOCK))
            continue
        if len(blocks) >= max_passages:
            break
        label = f"S{len(blocks) + 1}"
        left = budget_tokens - used
        chosen: _Block | None = None
        parent = (
            parents.get((leaf.document_id, leaf.parent_ordinal)) if leaf.parent_ordinal is not None else None
        )
        if (
            parent is not None
            and parent.tokens <= parent_cap_tokens
            and not any(b.overlaps(parent) for b in blocks)
        ):
            plabel = parent.anchor_label or leaf.anchor_label
            pc = cost(parent, label, plabel)
            if pc <= left:
                section = parent.anchor_section or leaf.anchor_section
                chosen = _Block(parent, "parent", [hit.chunk_id], hit.rank, pc, plabel, hit.score, section)
            else:
                skipped.append(SkippedBlock(chunk_id=parent.display_id, code=QueryCode.OVER_BUDGET))
        if chosen is None:
            lc = cost(leaf, label, leaf.anchor_label)
            if lc <= left:
                chosen = _Block(
                    leaf,
                    "leaf",
                    [hit.chunk_id],
                    hit.rank,
                    lc,
                    leaf.anchor_label,
                    hit.score,
                    leaf.anchor_section,
                )
            elif not blocks:
                raise QueryFailure(ErrorCode.WINDOW_OVERFLOW, QueryCode.WINDOW_OVERFLOW)
            else:
                skipped.append(SkippedBlock(chunk_id=hit.chunk_id, code=QueryCode.OVER_BUDGET))
                continue
        blocks.append(chosen)
        used += chosen.tokens
    top = fused[0].score
    passages = []
    for n, b in enumerate(blocks, start=1):
        file, title = doc_names(b.row.document_id)
        passages.append(
            Passage(
                label=f"S{n}",
                chunk_id=b.row.display_id,
                leaf_ids=b.leaf_ids,
                document_id=b.row.document_id,
                level=b.level,  # type: ignore[arg-type]
                text=b.row.text,
                char_start=b.row.char_start,
                char_end=b.row.char_end,
                page_start=b.row.page_start,
                page_end=b.row.page_end,
                printed_page=b.row.printed_page,
                anchor_label=b.anchor_label,
                trail=b.row.trail,
                title=title,
                file=file,
                tokens=b.tokens,
                fused_rank=b.fused_rank,
                score=(b.score / top) if top > 0 else None,
                anchor_section=b.anchor_section,
            )
        )
    return Selection(passages=passages, skipped=skipped, used_tokens=used)
