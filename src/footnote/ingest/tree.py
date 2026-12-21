"""I4 tree + page map: one source of truth (statutes, `Section n`, decisions, clauses, generic). Owner: P2-B."""

from __future__ import annotations

from footnote.ingest.model import DocContext, NormaliseResult, TreeResult
from footnote.runs.stage import StageTimer

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def build_tree(ctx: DocContext, rec: StageTimer, normalised: NormaliseResult) -> TreeResult:
    """doc = model.assemble(normalised); nodes over doc.text offsets. No numbering -> generic tree by font size,
    rec.status warn + note no_numbering. Uploads: detect the family here (TreeResult.family)."""
    raise NotImplementedError("P2-B: tree.build_tree")
