"""I5 chunk: dispatch to chunk_law / chunk_generic by family, coverage audit, hard leaf max. Owner: P2-B."""

from __future__ import annotations

from footnote.ingest.model import ChunkResult, DocContext, TreeResult
from footnote.runs.stage import StageTimer

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def chunk(ctx: DocContext, rec: StageTimer, tree: TreeResult) -> ChunkResult:
    """Invariant: chunk.text == tree.doc.text[char_start:char_end]. Gap > ingest.coverage_gap_warn -> warn
    coverage_gap; a leaf > chunking.leaf_hard_max_tokens -> IngestFailure(leaf_over_max)."""
    raise NotImplementedError("P2-B: chunk.chunk")
