"""I1 triage: per page chars, printable, word-likeness, image cover, columns, table guess, rotation, lane. Owner: P2-A."""

from __future__ import annotations

from footnote.ingest.model import DocContext, TriageResult
from footnote.runs.stage import StageTimer

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def triage(ctx: DocContext, rec: StageTimer) -> TriageResult:
    """Read `ctx.pdf` with pypdfium2. Raise IngestFailure(pdf_encrypted|pdf_broken|too_many_pages).
    Fill rec.output (pages, lane counts) and rec.detail = TriageDetail(...).model_dump(mode="json")."""
    raise NotImplementedError("P2-A: triage.triage")
