"""Generic chunker (F5-F12, plan 5.1): clauses and sub-clauses for contracts and terms, ~generic_words word windows
(generic_overlap_words overlap) for prose, row groups for tables (rows are atomic, the header row rides in the
trail of later groups); parent = the clause / heading section / table, capped and windowed. Owner: P2-B.

Contract clauses numbered `§ n` still set `anchors.section` / `anchors.para` (`§ 4 Abs. 1`), with `law` empty
(decision P9). The shared engine lives in `chunk.build_chunks`.
"""

from __future__ import annotations

from footnote.ingest.chunk import build_chunks
from footnote.ingest.model import Chunk, TreeResult
from footnote.settings import Settings


def chunk_generic(tree: TreeResult, settings: Settings) -> list[Chunk]:
    """Leaves + parents of a contract / terms / generic tree, ordinals 0..n-1 in document order."""
    return build_chunks(tree, settings, "generic")


__all__ = ["chunk_generic"]
