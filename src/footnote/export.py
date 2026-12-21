"""`make export`: write the Proof page's results snapshot (`web/public/data/results/latest.json`).

Reads the test-split run files in `docs/results/` (`"split": "test"`), picks one headline run per provider by the
same rule as `scripts/readme_numbers.py` (the run named in `docs/results/headline.yaml`, else the median
correctly-cited count, PREREGISTRATION 5; never recency) and writes its metrics in the `ResultsLatest` shape
(`web/src/api/schemas.ts`, key convention in `footnote.evalrun.export`).

Only numbers and run ids leave: no question, quote or passage text. A provider without test runs is left out, so
the page shows "—" for it, never a zero. Answer-correctness keys are dropped unless the run was judged (an unjudged
run carries 0.0 placeholders there).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from footnote.runs.canonical import write_json
from footnote.settings import DEFAULT_SETTINGS_PATH, REPO_ROOT

RESULTS = REPO_ROOT / "docs" / "results"
OUT = REPO_ROOT / "web" / "public" / "data" / "results" / "latest.json"
JUDGED_PREFIX = "answer_correctness_"


def _value(v: Any) -> dict[str, Any] | None:
    if not isinstance(v, dict) or v.get("value") is None or not v.get("n"):
        return None
    lo, hi = v.get("ci_low", v.get("lo")), v.get("ci_high", v.get("hi"))
    return {"value": v["value"], "ci_low": lo, "ci_high": hi, "n": v["n"]}


def _cited_count(doc: dict[str, Any]) -> float:
    v = _value((doc.get("metrics") or {}).get("correctly_cited"))
    return round(v["value"] * v["n"]) if v else -1


def _named(results: Path) -> dict[str, str]:
    """provider -> run id from `headline.yaml` (flat `provider: run_id` or `{provider, run_id}` entries)."""
    path = results / "headline.yaml"
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None
    found: dict[str, str] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            rid = node.get("run_id") or node.get("run")
            if isinstance(node.get("provider"), str) and isinstance(rid, str):
                found.setdefault(node["provider"], rid)
            for k, v in node.items():
                if isinstance(v, str) and k in ("ollama", "nvidia"):
                    found.setdefault(k, v)
                else:
                    walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(doc)
    return found


def runs_by_provider(results: Path) -> dict[str, list[dict[str, Any]]]:
    by_prov: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(results.glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if (
            isinstance(doc, dict)
            and doc.get("split") == "test"
            and not doc.get("placeholder")
            and isinstance(doc.get("metrics"), dict)
        ):
            by_prov.setdefault(str(doc.get("provider")), []).append(doc)
    return by_prov


def headline(docs: list[dict[str, Any]], named: str | None) -> dict[str, Any]:
    valid = [d for d in docs if not d.get("invalid")] or docs
    pick = next((d for d in valid if d.get("run_id") == named), None)
    if pick is None:
        ranked = sorted(valid, key=lambda d: (_cited_count(d), str(d.get("run_id"))))
        pick = ranked[(len(ranked) - 1) // 2]
    return pick


def latest(results: Path, headline_provider: str) -> dict[str, Any]:
    by_prov = runs_by_provider(results)
    if not by_prov:
        return {"placeholder": True, "run_id": None, "created_at": None, "metrics": []}
    named = _named(results)
    picks = {p: headline(docs, named.get(p)) for p, docs in sorted(by_prov.items())}
    by_key: dict[str, dict[str, Any]] = {}
    for prov, doc in picks.items():
        for k, v in sorted(doc["metrics"].items()):
            if JUDGED_PREFIX in k and not doc.get("judge_run"):
                continue
            val = _value(v)
            if val is not None:
                by_key.setdefault(k, {})[prov] = val
    head = picks.get(headline_provider) or picks[min(picks)]
    return {
        "placeholder": False,
        "run_id": head.get("run_id"),
        "run_ids": {p: d.get("run_id") for p, d in picks.items()},
        "created_at": head.get("created_at"),
        "provider": head.get("provider"),
        "lock_sha256": head.get("lock_sha256"),
        "runs_per_provider": len(by_prov[str(head.get("provider"))]),
        "metrics": [{"key": k, "by_provider": by_key[k]} for k in sorted(by_key)],
    }


def cli_export(args: argparse.Namespace) -> int:
    cfg = yaml.safe_load(DEFAULT_SETTINGS_PATH.read_text(encoding="utf-8")) or {}
    doc = latest(RESULTS, str((cfg.get("eval") or {}).get("headline_provider", "ollama")))
    write_json(OUT, doc)
    print(
        f"wrote {OUT.relative_to(REPO_ROOT)}: {len(doc['metrics'])} metrics, runs {doc.get('run_ids') or '—'}"
    )
    return 0
