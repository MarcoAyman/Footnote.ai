"""`make export`: write the Proof page's results snapshot (`web/public/data/results/*.json`).

Reads the run files in `docs/results/` and writes four files in the shapes of `web/src/api/schemas.ts`:

- `latest.json` (`ResultsLatest`): the test-split runs (`"split": "test"`), one headline run per provider picked by
  the same rule as `scripts/readme_numbers.py` (the run named in `docs/results/headline.yaml`, else the median
  correctly-cited count, PREREGISTRATION 5; never recency), its metrics keyed as in `footnote.evalrun.export`.
- `providers.json` (`ResultsTable`): one row per provider with its model, digest, judge and test-run count.
- `repro.json` (`ResultsTable`): one row per test run, so the spread between repeat runs is visible.
- `dev_arms.json` (`ResultsTable`): the dev retrieval grid (`dev_arms.json`) and the chosen refusal threshold
  (`dev_refusal_curve.json`) as a note.

Each table carries `columns` (the display order; canonical JSON sorts the row keys) and `notes` (what is missing,
in words).

Only numbers, settings and run ids leave: no question, quote or passage text. A provider without test runs is left
out of `latest.json`, so the page shows "—" for it, never a zero, and the tables say in a note that it has no run.
Answer-correctness keys are dropped unless the run was judged (an unjudged run carries 0.0 placeholders there).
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
OUT_DIR = REPO_ROOT / "web" / "public" / "data" / "results"
OUT = OUT_DIR / "latest.json"
JUDGED_PREFIX = "answer_correctness_"
PROVIDERS = ("ollama", "nvidia")
LABEL = {"ollama": "Local (Ollama)", "nvidia": "Cloud (NVIDIA API)"}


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


# --- the three row tables (providers, repro, dev_arms) ----------------------------------------------------------


def _empty() -> dict[str, Any]:
    return {"placeholder": True, "run_id": None, "created_at": None, "columns": [], "rows": [], "notes": []}


def _count(doc: dict[str, Any], key: str) -> str | None:
    """A rate as "k of n" (k = value x n, rounded), or None when the run does not carry it."""
    v = _value((doc.get("metrics") or {}).get(key))
    return f"{round(v['value'] * v['n'])} of {v['n']}" if v else None


def _score(v: dict[str, Any] | None) -> str | None:
    if not v:
        return None
    if v["ci_low"] is None or v["ci_high"] is None:
        return f"{v['value']:.3f}"
    return f"{v['value']:.3f} ({v['ci_low']:.3f}–{v['ci_high']:.3f})"


def _pct(v: dict[str, Any] | None) -> str | None:
    return f"{100 * v['value']:.1f}%" if v else None


def _order(provs: list[str], headline_provider: str) -> list[str]:
    return sorted(provs, key=lambda p: (p != headline_provider, p))


def _no_run_notes(by_prov: dict[str, list[dict[str, Any]]]) -> list[str]:
    return [
        f'{LABEL[p]}: no test-split run is recorded, so its cells show "—".'
        for p in PROVIDERS
        if not by_prov.get(p)
    ]


def providers_table(results: Path, headline_provider: str) -> dict[str, Any]:
    """One row per provider: the model and digest its test runs pinned, the judge, how many runs, the headline."""
    by_prov = runs_by_provider(results)
    if not by_prov:
        return _empty()
    named = _named(results)
    rows, notes = [], []
    for p in _order(sorted(set(PROVIDERS) | set(by_prov)), headline_provider):
        docs = by_prov.get(p, [])
        pick = headline(docs, named.get(p)) if docs else {}
        pins = pick.get("pins") or {}
        rows.append(
            {
                "provider": LABEL.get(p, p),
                "model": pins.get("model"),
                "model_digest": pins.get("model_digest"),
                "judge_model": pins.get("judge_model"),
                "test_runs": len(docs),
                "headline_run": pick.get("run_id"),
            }
        )
        if docs and not any((d.get("pins") or {}).get("model_digest") for d in docs):
            notes.append(f"{LABEL.get(p, p)}: no model digest is recorded; the model name is the pin.")
        if docs and not any((d.get("pins") or {}).get("judge_model") for d in docs):
            notes.append(
                f"{LABEL.get(p, p)}: no judge model ran, so no judged answer correctness is reported."
            )
    head = _headline_doc(by_prov, named, headline_provider)
    return {
        "placeholder": False,
        "run_id": head.get("run_id"),
        "created_at": head.get("created_at"),
        "provider": head.get("provider"),
        "columns": list(rows[0]),
        "rows": rows,
        "notes": _no_run_notes(by_prov) + notes,
    }


def repro_table(results: Path, headline_provider: str) -> dict[str, Any]:
    """One row per test run (every repeat, headline marked): the headline measures as counts, status, refusals."""
    by_prov = runs_by_provider(results)
    if not by_prov:
        return _empty()
    named = _named(results)
    rows = []
    for p in _order(list(by_prov), headline_provider):
        pick = headline(by_prov[p], named.get(p)).get("run_id")
        for d in sorted(by_prov[p], key=lambda d: str(d.get("run_id"))):
            reasons = d.get("refusals_by_reason")
            rows.append(
                {
                    "run_id": d.get("run_id"),
                    "provider": LABEL.get(p, p),
                    "recorded": d.get("created_at"),
                    "headline": "yes (median)" if d.get("run_id") == pick else "no",
                    "status": "invalid" if d.get("invalid") else "valid",
                    "mrr_at_10": _score(_value((d.get("metrics") or {}).get("mrr_at_10"))),
                    "correctly_cited": _count(d, "correctly_cited"),
                    "refusal_accuracy": _count(d, "refusal_accuracy"),
                    "false_refusals": _count(d, "false_refusal_rate"),
                    "refusals_by_reason": (
                        ", ".join(f"{k} {v}" for k, v in sorted(reasons.items()))
                        if isinstance(reasons, dict)
                        else None
                    ),
                }
            )
    head = _headline_doc(by_prov, named, headline_provider)
    return {
        "placeholder": False,
        "run_id": head.get("run_id"),
        "created_at": head.get("created_at"),
        "provider": head.get("provider"),
        "columns": list(rows[0]),
        "rows": rows,
        "notes": _no_run_notes(by_prov),
    }


def dev_arms_table(results: Path) -> dict[str, Any]:
    """The dev retrieval grid, one row per setting, and the chosen refusal threshold as a note."""
    arms = _load(results / "dev_arms.json")
    if not arms or arms.get("placeholder") or not arms.get("rows"):
        return _empty()
    rows = []
    for r in arms["rows"]:
        role = "chosen" if r.get("chosen") else ("starting" if r.get("starting") else "")
        rows.append(
            {
                "setting": role or None,
                "rrf_k": r.get("rrf_k"),
                "anchor": r.get("anchor"),
                "bm25": r.get("bm25"),
                "dense": r.get("dense"),
                "mrr_at_10": _score(_value(r.get("mrr_at_10"))),
                "ndcg_at_10": _score(_value(r.get("ndcg_at_10"))),
                "recall_at_5": _pct(_value(r.get("recall_at_5"))),
                "recall_at_10": _pct(_value(r.get("recall_at_10"))),
                "n": (_value(r.get("mrr_at_10")) or {}).get("n"),
                "run_id": r.get("run_id"),
            }
        )
    notes = []
    if arms.get("rule"):
        notes.append(f"Dev split, retrieval only, no answer model. Rule: {arms['rule']}.")
    curve = _load(results / "dev_refusal_curve.json")
    c = (curve or {}).get("chosen") or {}
    if curve and not curve.get("placeholder") and c:
        notes.append(
            f"Refusal threshold (dev_refusal_curve.json): grade_low_min {c.get('grade_low_min')}; retrieval-stage "
            f"refusal accuracy {100 * c.get('refusal_accuracy', 0):.1f}% ({c.get('refused_unanswerable')} of "
            f"{curve.get('n_unanswerable')}) at {100 * c.get('false_refusal_rate', 0):.1f}% false refusals "
            f"({c.get('refused_answerable')} of {curve.get('n_answerable')})."
        )
    chosen = next((r for r in arms["rows"] if r.get("chosen")), {})
    return {
        "placeholder": False,
        "run_id": chosen.get("run_id"),
        "created_at": None,
        "provider": None,
        "columns": list(rows[0]),
        "rows": rows,
        "notes": notes,
    }


def _load(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _headline_doc(
    by_prov: dict[str, list[dict[str, Any]]], named: dict[str, str], headline_provider: str
) -> dict[str, Any]:
    prov = headline_provider if headline_provider in by_prov else min(by_prov)
    return headline(by_prov[prov], named.get(prov))


def cli_export(args: argparse.Namespace) -> int:
    cfg = yaml.safe_load(DEFAULT_SETTINGS_PATH.read_text(encoding="utf-8")) or {}
    head = str((cfg.get("eval") or {}).get("headline_provider", "ollama"))
    doc = latest(RESULTS, head)
    write_json(OUT, doc)
    print(
        f"wrote {OUT.relative_to(REPO_ROOT)}: {len(doc['metrics'])} metrics, runs {doc.get('run_ids') or '—'}"
    )
    for name, table in (
        ("providers", providers_table(RESULTS, head)),
        ("repro", repro_table(RESULTS, head)),
        ("dev_arms", dev_arms_table(RESULTS)),
    ):
        path = OUT_DIR / f"{name}.json"
        write_json(path, table)
        print(f"wrote {path.relative_to(REPO_ROOT)}: {len(table['rows'])} rows")
    return 0
