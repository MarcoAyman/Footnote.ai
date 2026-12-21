"""Law chunker (F1-F4, plan 5.1): one Abs. / subsection per leaf (the whole § when it has none), Rn. for decisions,
Rz./Tz. for guidance; parent = the § / decision part / numbered section, capped and windowed. Owner: P2-B.

Long leaves are split at Satz boundaries (superscript Satz markers, Nr. items, else sentence ends) and flagged
`split`; editorial notes are their own leaves (flag `editorial`); Anlagen keep their namespace (flag `anlage`,
label `Anlage n § m`). The shared engine lives in `chunk.build_chunks`.
"""

from __future__ import annotations

from footnote.ingest.chunk import build_chunks
from footnote.ingest.model import Chunk, TreeResult
from footnote.settings import Settings


def chunk_law(tree: TreeResult, settings: Settings) -> list[Chunk]:
    """Leaves + parents of a statute / decision / guidance tree, ordinals 0..n-1 in document order."""
    return build_chunks(tree, settings, "law")


__all__ = ["chunk_law"]
