"""I3 normalise: clean without losing positions (config/normalise.yaml), with an edit ledger. Owner: P2-A."""

from __future__ import annotations

from footnote.ingest.model import ConvertResult, DocContext, NormaliseResult
from footnote.runs.stage import StageTimer

STAGE_VERSION = 1  # bump when the output for the same input changes (resume fingerprint)


def normalise(ctx: DocContext, rec: StageTimer, converted: ConvertResult) -> NormaliseResult:
    """Read printed pages from running footers/headers, then remove them; keep WordBox offsets aligned with the
    cleaned text. A step over its change-share limit -> rec.status warn + note normalise_change_share."""
    raise NotImplementedError("P2-A: normalise.normalise")
