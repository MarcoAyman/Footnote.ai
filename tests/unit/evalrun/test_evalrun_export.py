"""footnote.evalrun.export: metrics.json -> the keys web/src/views/proof/results-model.ts reads."""

import json

from footnote.evalrun import export


def _ci(v, n):
    return {
        "value": v,
        "lo": v - 0.1 if v is not None else None,
        "hi": v + 0.1 if v is not None else None,
        "n": n,
    }


def _write(d, metrics):
    d.mkdir(parents=True, exist_ok=True)
    (d / "metrics.json").write_text(json.dumps({"metrics": metrics}), encoding="utf-8")


def _run(tmp_path, name, retrieval_only=False):
    run = tmp_path / name
    (run / "stage0-setup").mkdir(parents=True)
    (run / "stage0-setup" / "setup.json").write_text(
        json.dumps({"provider": "ollama", "retrieval_only": retrieval_only, "slice": False}), encoding="utf-8"
    )
    m = run / "stage7-metrics"
    _write(
        m,
        {
            "mrr_at_10": _ci(0.7, 48),
            "correctly_cited": _ci(0.6, 48),
            "refusal_accuracy": _ci(0.9, 12),
            "refusals_by_reason": {"code": 4},
            "judge_run": False,
            "answer_correctness_all": _ci(None, 0),
        },
    )
    _write(m / "by_type" / "A1", {"mrr_at_10": _ci(0.8, 11), "refusal_accuracy": _ci(None, 0)})
    _write(m / "by_type" / "U1", {"mrr_at_10": _ci(None, 0), "refusal_accuracy": _ci(1.0, 4)})
    return m


def test_run_keys(tmp_path):
    keys = export.run_keys(_run(tmp_path, "r"))
    assert keys["mrr_at_10"] == {"value": 0.7, "ci_low": 0.6, "ci_high": 0.7999999999999999, "n": 48}
    assert set(keys) == {
        "mrr_at_10",
        "correctly_cited",
        "refusal_accuracy",
        "type.A1.mrr_at_10",
        "type.U1.refusal_accuracy",
    }


def test_retrieval_only_drops_generation_keys(tmp_path):
    keys = export.run_keys(_run(tmp_path, "r"), retrieval_only=True)
    assert "correctly_cited" not in keys and "mrr_at_10" in keys


def test_write_keys_reads_setup(tmp_path):
    m = _run(tmp_path, "r", retrieval_only=True)
    doc = json.loads(export.write_keys(m).read_text(encoding="utf-8"))
    assert doc["provider"] == "ollama" and "correctly_cited" not in doc["metrics"]


def test_latest_document_shape(tmp_path):
    local, cloud, sl = _run(tmp_path, "a"), _run(tmp_path, "b"), _run(tmp_path, "c")
    doc = export.latest_document({"ollama": local, "nvidia": cloud}, {"ollama": sl}, lock_sha256="f" * 64)
    assert doc["placeholder"] is False and doc["lock_sha256"] == "f" * 64
    rows = {r["key"]: r["by_provider"] for r in doc["metrics"]}
    assert set(rows["mrr_at_10"]) == {"ollama", "nvidia"}
    assert set(rows["slice.redistributable.mrr_at_10"]) == {"ollama"}
    assert "type.U1.refusal_accuracy" in rows
    assert [r["key"] for r in doc["metrics"]] == sorted(rows)
