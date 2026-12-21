"""I2 convert: positioned elements per lane (text: pypdfium2; layout + OCR: Docling on CPU). Owner: P2-A."""

from __future__ import annotations

from footnote.ingest.model import ConvertResult, DocContext, TriageResult
from footnote.runs.stage import StageTimer

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def convert(ctx: DocContext, rec: StageTimer, triage: TriageResult) -> ConvertResult:
    """A lane error falls to the next lane (note lane_fallback); an empty page is listed (empty_page). Docling runs
    with TMPDIR=ctx.workdir and models from ingest.docling_artifacts_dir; call ctx.check_deadline() between pages."""
    raise NotImplementedError("P2-A: convert.convert")
