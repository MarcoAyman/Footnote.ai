"""Metrics re-keyed for the web proof page (`web/src/views/proof/results-model.ts`).

Key convention of `results/latest.json` `metrics[].key`:
- `<metric>`: the whole split (e.g. `mrr_at_10`);
- `type.<A1..U3>.<metric>`: one question type (from `stage7-metrics/by_type/<T>/metrics.json`);
- `slice.redistributable.<metric>`: the whole split of a run on the redistributable slice index.

A value is `{value, ci_low, ci_high, n}`; a metric with n = 0 or no value is left out (the page shows a dash).
Only numbers leave the run directory: no question, quote or passage text.

`write_keys` stores one run's keys beside its metrics (`keys.json`); `latest_document` merges the headline runs
of each provider into the `ResultsLatest` shape for the snapshot exporter (`make export`, P6), which picks the runs
by rule (`docs/results/headline.yaml`), never by recency.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from footnote.runs.canonical import write_json

GENERATION_KEYS = {
    "correctly_cited",
    "exact_citation",
    "fabricated_quote_rate",
    "answer_correctness_answered",
    "answer_correctness_all",
}


def _value(v: Any) -> dict[str, Any] | None:
    if not isinstance(v, dict) or v.get("value") is None or not v.get("n"):
        return None
    if not {"lo", "hi"} <= v.keys():
        return None
    return {"value": v["value"], "ci_low": v["lo"], "ci_high": v["hi"], "n": v["n"]}


def flat(
    metrics_doc: dict[str, Any], prefix: str = "", retrieval_only: bool = False
) -> dict[str, dict[str, Any]]:
    out = {}
    for k, v in sorted((metrics_doc.get("metrics") or {}).items()):
        if retrieval_only and k in GENERATION_KEYS:
            continue
        val = _value(v)
        if val is not None:
            out[prefix + k] = val
    return out


def run_keys(metrics_dir: Path, retrieval_only: bool = False, slice_run: bool = False) -> dict[str, dict]:
    """Every key of one run (whole split + per type), or the slice keys for a slice run."""
    doc = json.loads((metrics_dir / "metrics.json").read_text(encoding="utf-8"))
    if slice_run:
        return flat(doc, "slice.redistributable.", retrieval_only)
    keys = flat(doc, "", retrieval_only)
    by_type = metrics_dir / "by_type"
    if by_type.is_dir():
        for d in sorted(p for p in by_type.iterdir() if (p / "metrics.json").is_file()):
            tdoc = json.loads((d / "metrics.json").read_text(encoding="utf-8"))
            keys.update(flat(tdoc, f"type.{d.name}.", retrieval_only))
    return keys


def _manifest(metrics_dir: Path) -> dict[str, Any]:
    setup = metrics_dir.parent / "stage0-setup" / "setup.json"
    return json.loads(setup.read_text(encoding="utf-8")) if setup.is_file() else {}


def write_keys(metrics_dir: Path) -> Path:
    setup = _manifest(metrics_dir)
    keys = run_keys(metrics_dir, bool(setup.get("retrieval_only")), bool(setup.get("slice")))
    path = metrics_dir / "keys.json"
    write_json(path, {"provider": setup.get("provider"), "metrics": keys})
    return path


def latest_document(
    runs: dict[str, Path],
    slices: dict[str, Path] | None = None,
    *,
    lock_sha256: str | None = None,
    runs_per_provider: int | None = None,
    run_id: str | None = None,
    created_at: str | None = None,
    provider: str | None = None,
) -> dict[str, Any]:
    """`results/latest.json`: `runs` / `slices` map a provider to the stage7-metrics directory of its headline run."""
    by_key: dict[str, dict[str, Any]] = {}
    for prov, d in sorted(runs.items()):
        for k, v in run_keys(d).items():
            by_key.setdefault(k, {})[prov] = v
    for prov, d in sorted((slices or {}).items()):
        for k, v in run_keys(d, slice_run=True).items():
            by_key.setdefault(k, {})[prov] = v
    return {
        "placeholder": False,
        "run_id": run_id,
        "created_at": created_at,
        "provider": provider,
        "lock_sha256": lock_sha256,
        "runs_per_provider": runs_per_provider,
        "metrics": [{"key": k, "by_provider": by_key[k]} for k in sorted(by_key)],
    }
