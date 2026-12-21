"""`footnote.export`: the Proof snapshot picks the median run by rule and carries numbers only."""

from __future__ import annotations

import json
from pathlib import Path

from footnote.export import dev_arms_table, latest, providers_table, repro_table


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


def test_tables_carry_every_run_and_say_what_is_missing(tmp_path: Path) -> None:
    _run(
        tmp_path,
        "r1",
        7,
        pins={"provider": "nvidia", "model": "m-cloud", "model_digest": None, "judge_model": None},
    )
    _run(tmp_path, "r2", 5, refusals_by_reason={"code": 2, "model": 1})
    _run(tmp_path, "r3", 6)

    prov = providers_table(tmp_path, "nvidia")
    assert prov["placeholder"] is False and prov["columns"] == list(prov["rows"][0])
    by_name = {r["provider"]: r for r in prov["rows"]}
    assert by_name["Cloud (NVIDIA API)"]["test_runs"] == 3
    assert by_name["Cloud (NVIDIA API)"]["headline_run"] == "r3"
    assert by_name["Local (Ollama)"] == {
        "provider": "Local (Ollama)",
        "model": None,
        "model_digest": None,
        "judge_model": None,
        "test_runs": 0,
        "headline_run": None,
    }
    assert any(n.startswith("Local (Ollama): no test-split run") for n in prov["notes"])

    repro = repro_table(tmp_path, "nvidia")
    assert [r["run_id"] for r in repro["rows"]] == ["r1", "r2", "r3"]
    assert [r["headline"] for r in repro["rows"]] == ["no", "no", "yes (median)"]
    assert repro["rows"][0]["correctly_cited"] == "7 of 10"
    assert repro["rows"][1]["refusals_by_reason"] == "code 2, model 1"
    assert repro["rows"][0]["mrr_at_10"] is None  # the run carries no overall MRR: "—", not a number
    assert any("Local (Ollama)" in n for n in repro["notes"])

    # numbers, settings and run ids only: the written tables carry no free text from the run files
    text = json.dumps([prov, repro])
    assert "quote" not in text and "question" not in text

    missing = tmp_path / "missing"
    for table in (
        providers_table(missing, "nvidia"),
        repro_table(missing, "nvidia"),
        dev_arms_table(missing),
    ):
        assert table["placeholder"] is True and table["rows"] == []


def test_dev_arms_table_marks_chosen_and_starting(tmp_path: Path) -> None:
    def row(k: int, chosen: bool, starting: bool) -> dict[str, object]:
        ci = {"value": 0.5, "lo": 0.4, "hi": 0.6, "n": 48}
        return {
            "rrf_k": k,
            "anchor": 1.0,
            "bm25": 1.0,
            "dense": 1.0,
            "chosen": chosen,
            "starting": starting,
            "mrr_at_10": ci,
            "ndcg_at_10": ci,
            "recall_at_5": ci,
            "recall_at_10": ci,
            "run_id": f"t{k}",
        }

    arms = {
        "placeholder": False,
        "rule": "argmax dev MRR@10",
        "rows": [row(60, False, True), row(30, True, False)],
    }
    curve = {
        "placeholder": False,
        "n_answerable": 48,
        "n_unanswerable": 12,
        "chosen": {
            "grade_low_min": 0.61,
            "refusal_accuracy": 0.666667,
            "refused_unanswerable": 8,
            "false_refusal_rate": 0.020833,
            "refused_answerable": 1,
        },
    }
    (tmp_path / "dev_arms.json").write_text(json.dumps(arms), encoding="utf-8")
    (tmp_path / "dev_refusal_curve.json").write_text(json.dumps(curve), encoding="utf-8")

    doc = dev_arms_table(tmp_path)

    assert doc["run_id"] == "t30"
    assert [r["setting"] for r in doc["rows"]] == ["starting", "chosen"]
    assert doc["rows"][1]["mrr_at_10"] == "0.500 (0.400–0.600)" and doc["rows"][1]["recall_at_5"] == "50.0%"
    assert doc["rows"][1]["n"] == 48
    assert any("grade_low_min 0.61" in n and "8 of 12" in n and "1 of 48" in n for n in doc["notes"])
