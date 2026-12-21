"""Stage 7: metrics computed by `eval/tools/metrics.py` in a separate process (plan 10.5, 10.7).

Nothing here computes a metric. The run hands its result rows to the frozen eval kit, which never imports
`footnote`, so the measurement stays independent of the code it measures. Layout of `stage7-metrics/`:

- `metrics.json`, `items.jsonl`: the whole split;
- `by_type/<T>/metrics.json`, `by_type/<T>/items.jsonl`: the same tool on the items of one question type
  (`--subset`), so per-type numbers carry their own bootstrap interval;
- `keys.json`: the numbers re-keyed for the web proof page (`footnote.evalrun.export`).

Everything is canonical JSON, so `footnote eval rescore` can compare a recomputation byte for byte.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from footnote.settings import REPO_ROOT

METRICS_DIR = "stage7-metrics"
RESULTS = "results.jsonl"


class ScoringError(Exception):
    """metrics.py exited non-zero; the message holds its last stderr line only."""


def _metrics(items: Path, results: Path, out: Path, subset: Path | None = None) -> None:
    cmd = [sys.executable, "-m", "eval.tools.metrics", "--items", str(items), "--results", str(results)]
    cmd += ["--out", str(out)]
    if subset is not None:
        cmd += ["--subset", str(subset)]
    p = subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if p.returncode != 0:
        tail = (p.stderr.strip().splitlines() or ["no output"])[-1]
        raise ScoringError(f"eval/tools/metrics.py failed: {tail[:300]}")


def score_run(run_dir: Path, items_path: Path, out: Path | None = None) -> dict[str, Any]:
    """Run metrics.py over `run_dir/results.jsonl` (whole split, then per type) into `out`
    (default `run_dir/stage7-metrics`). Returns the whole-split metrics document."""
    from footnote.evalrun import export

    out = out or run_dir / METRICS_DIR
    out.mkdir(parents=True, exist_ok=True)
    results = run_dir / RESULTS
    _metrics(items_path, results, out)
    by_type: dict[str, list[str]] = {}
    for line in items_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            it = json.loads(line)
            by_type.setdefault(it["type"], []).append(it["id"])
    for t, ids in sorted(by_type.items()):
        d = out / "by_type" / t
        d.mkdir(parents=True, exist_ok=True)
        subset = d / "subset.txt"
        subset.write_text("".join(f"{i}\n" for i in sorted(ids)), encoding="utf-8")
        _metrics(items_path, results, d, subset)
    doc = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
    export.write_keys(out)
    return doc


def metric_files(d: Path) -> list[Path]:
    """Every file of a stage7-metrics directory, relative, sorted (the rescore comparison set)."""
    return sorted(p.relative_to(d) for p in d.rglob("*") if p.is_file())
