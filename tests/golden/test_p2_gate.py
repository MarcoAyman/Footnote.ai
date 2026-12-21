"""P2 gate over a finished library ingest run (plan P2). Set FOOTNOTE_GATE_RUN=<run id> to run it."""

import json
import os
from pathlib import Path

import pytest

from footnote.ingest import model as m
from footnote.ingest.pipeline import run_status

RUN = os.environ.get("FOOTNOTE_GATE_RUN")
pytestmark = pytest.mark.skipif(not RUN, reason="set FOOTNOTE_GATE_RUN=<ingest run id>")


@pytest.fixture(scope="module")
def run_dir(settings) -> Path:
    return settings.resolve(settings.paths.runs_dir) / RUN


def _stage(run_dir: Path, did: str, n: int) -> dict:
    return json.loads((run_dir / "docs" / did / f"stage{n}.json").read_text(encoding="utf-8"))


def test_at_least_97_searchable_ready_and_failures_have_codes(run_dir):
    man = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert man["searchable_ready"] >= 97 and man["documents"] == 100
    codes = {e.value for e in m.IngestError}
    assert all(v.split(":")[-1] in codes for v in man["failed"].values())
    st = run_status(run_dir)
    unsearchable = {d["doc_key"] for d in st["documents"] if d["warnings"].get("not_searchable")}
    assert unsearchable == {"B29", "C08", "C20"}


def test_section_probe_and_coverage(run_dir, settings):
    for d in run_status(run_dir)["documents"]:
        src = json.loads((run_dir / "docs" / d["document_id"] / "source.json").read_text(encoding="utf-8"))
        fam = src.get("family")
        if fam in m.PROBE_GATED:
            probe = _stage(run_dir, d["document_id"], 6)["detail"]["probe"]
            assert probe["share"] >= settings.ingest.probe_min_share, d["doc_key"]
        if fam in m.COVERAGE_GATED and src["searchable"]:
            gap = _stage(run_dir, d["document_id"], 5)["detail"]["coverage"]["gap_share"]
            assert gap <= settings.ingest.coverage_gap_warn, d["doc_key"]
