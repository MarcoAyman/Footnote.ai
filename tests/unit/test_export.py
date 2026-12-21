"""`footnote.export`: the Proof snapshot picks the median run by rule and carries numbers only."""

from __future__ import annotations

import json
from pathlib import Path

from footnote.export import latest


def _run(tmp: Path, rid: str, cited: int, **extra: object) -> None:
    doc = {
        "split": "test",
        "provider": "nvidia",
        "run_id": rid,
        "created_at": "2026-12-21T20:00:00Z",
        "lock_sha256": "ab" * 32,
        "judge_run": False,
        "metrics": {
            "correctly_cited": {"value": cited / 10, "ci_low": 0.1, "ci_high": 0.9, "n": 10},
            "answer_correctness_all": {"value": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 10},
            "type.A1.mrr_at_10": {"value": 0.5, "ci_low": 0.4, "ci_high": 0.6, "n": 3},
            "recall_at_5": {"value": None, "n": 0},
        },
        **extra,
    }
    (tmp / f"test_nvidia_{rid}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_latest_picks_median_run_and_leaves_local_out(tmp_path: Path) -> None:
    _run(tmp_path, "r1", 7)
    _run(tmp_path, "r2", 5)
    _run(tmp_path, "r3", 6)
    _run(tmp_path, "r4", 9, invalid=True)
    (tmp_path / "dev_run.json").write_text(json.dumps({"split": "dev", "metrics": {}}), encoding="utf-8")

    doc = latest(tmp_path, "nvidia")

    assert doc["placeholder"] is False
    assert doc["run_id"] == "r3" and doc["run_ids"] == {"nvidia": "r3"}
    assert doc["runs_per_provider"] == 4
    keys = {m["key"]: m["by_provider"] for m in doc["metrics"]}
    assert keys["correctly_cited"] == {"nvidia": {"value": 0.6, "ci_low": 0.1, "ci_high": 0.9, "n": 10}}
    assert "type.A1.mrr_at_10" in keys
    assert "answer_correctness_all" not in keys  # unjudged run: no 0.0 placeholder
    assert "recall_at_5" not in keys  # n = 0: the page shows a dash
    assert all("ollama" not in v for v in keys.values())  # no local runs: "—", never zero
    assert latest(tmp_path / "missing", "nvidia")["placeholder"] is True
