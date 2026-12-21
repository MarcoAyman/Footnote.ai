"""I6 metadata + probe: document metadata, ref_laws, section probe, locator check (pdftotext). Owner: P2-B."""

from __future__ import annotations

from footnote.ingest.model import ChunkResult, DocContext, MetadataResult, TreeResult
from footnote.runs.stage import StageTimer

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def extract_metadata(
    ctx: DocContext, rec: StageTimer, tree: TreeResult, chunks: ChunkResult
) -> MetadataResult:
    """Probe below ingest.probe_min_share on a statute -> warn probe_low; locator below ingest.locator_min_share ->
    warn locator_low. pdftotext reads ctx.pdf_path (in /dev/shm for uploads)."""
    raise NotImplementedError("P2-B: metadata.extract_metadata")
