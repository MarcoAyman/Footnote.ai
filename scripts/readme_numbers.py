"""Write the README results block from the results files only (`make readme`).

Reads `docs/results/*.json` (plus `docs/results/headline.yaml` and `eval/test_runs.jsonl` when present), the
pre-registered settings in `config/settings.yaml` and the git tags of the freeze, and rewrites the text between
`<!-- numbers:start -->` and `<!-- numbers:end -->` in README.md. Nothing is typed by hand: a number that no
results file holds is printed as "—".

Test split (the headline), in this order of preference:
1. `latest.json` (`docs/results/`, else `web/public/data/results/`) when it is not a placeholder: the headline run
   of each provider, already chosen by `make export`;
2. otherwise every `docs/results/*.json` with `"split": "test"`: grouped by provider, the run named in
   `headline.yaml` if it names one, else the run with the median correctly-cited count (PREREGISTRATION 5).

  python scripts/readme_numbers.py           rewrite README.md
  python scripts/readme_numbers.py --check   exit 1 if README.md is not up to date
  python scripts/readme_numbers.py --print   print the block only
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
RESULTS = ROOT / "docs" / "results"
WEB_LATEST = ROOT / "web" / "public" / "data" / "results" / "latest.json"
SETTINGS = ROOT / "config" / "settings.yaml"
TEST_RUNS = ROOT / "eval" / "test_runs.jsonl"
HUMAN_SUBSET = ROOT / "eval" / "labels" / "human_subset.csv"
LOCK = ROOT / "eval" / "testset" / "de_v1.lock"
START, END = "<!-- numbers:start -->", "<!-- numbers:end -->"
DASH = "—"

# (key, label, kind): kind "rate" prints a percentage, "score" three decimals.
ROWS: list[tuple[str, str, str]] = [
    ("mrr_at_10", "**MRR@10**, quote level (headline)", "score"),
    ("correctly_cited", "**Correctly cited** answers (headline)", "rate"),
    ("refusal_accuracy", "**Refusal accuracy** (headline)", "rate"),
    ("recall_at_5", "Recall@5", "rate"),
    ("recall_at_10", "Recall@10", "rate"),
    ("ndcg_at_10", "nDCG@10", "score"),
    ("exact_citation", "Exact citation, of answered", "rate"),
    (
        "fabricated_quote_rate",
        "Fabricated-quote rate, share of raw citations (lower is better)",
        "citation_rate",
    ),
    ("false_refusal_rate", "False refusals (lower is better)", "rate"),
    ("refusal_accuracy_by_code_U1", "Refusal accuracy, U1 (law not in scope: by code)", "rate"),
    ("refusal_accuracy_by_evidence_U2_U3", "Refusal accuracy, U2 + U3 (by grade or model)", "rate"),
    ("slice.redistributable.mrr_at_10", "MRR@10, redistributable slice (own index)", "score"),
    ("slice.redistributable.correctly_cited", "Correctly cited, redistributable slice", "rate"),
]
JUDGED = ("answer_correctness_all", "Answer correctness, judged (secondary, uncalibrated)", "rate")
PROVIDER_LABEL = {"ollama": "Local (Ollama)", "nvidia": "Cloud (NVIDIA API)"}


# --- reading -------------------------------------------------------------------------------------------------


def load_json(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def rel(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def settings() -> dict[str, Any]:
    return yaml.safe_load(SETTINGS.read_text(encoding="utf-8")) or {}


def git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return out.stdout.strip() if out.returncode == 0 else ""


def tag_commit(tag: str) -> str:
    return git("rev-list", "-n", "1", "--abbrev-commit", tag) if git("tag", "-l", tag) else ""


def metric(doc_metrics: Any, key: str) -> dict[str, Any] | None:
    """A `{value, ci_low, ci_high, n}` value from a run document's `metrics` map (also accepts `lo`/`hi`)."""
    if not isinstance(doc_metrics, dict):
        return None
    v = doc_metrics.get(key)
    if not isinstance(v, dict) or v.get("value") is None or not v.get("n"):
        return None
    lo, hi = v.get("ci_low", v.get("lo")), v.get("ci_high", v.get("hi"))
    return {"value": v["value"], "ci_low": lo, "ci_high": hi, "n": v["n"]}


def model_of(doc: dict[str, Any] | None, provider: str, cfg: dict[str, Any]) -> tuple[str, bool]:
    """The answerer model: from the run's pins when the file has them (True), else the pinned setting (False)."""
    pins = (doc or {}).get("pins") or {}
    if pins.get("model"):
        return str(pins["model"]), True
    if provider == "ollama":
        return str(cfg.get("providers", {}).get("ollama", {}).get("chat_model", DASH)), False
    if provider == "nvidia":
        return str(cfg.get("eval", {}).get("cloud_answerer", DASH)), False
    return DASH, False


def headline_names() -> dict[str, str]:
    """provider -> run id from `docs/results/headline.yaml`, for whichever simple shape it has."""
    path = RESULTS / "headline.yaml"
    if not path.is_file():
        return {}
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    found: dict[str, str] = {}

    def walk(node: Any, provider: str | None = None) -> None:
        if isinstance(node, dict):
            prov = node.get("provider") if isinstance(node.get("provider"), str) else provider
            rid = node.get("run_id") or node.get("run")
            if prov and isinstance(rid, str):
                found.setdefault(prov, rid)
            for k, v in node.items():
                if isinstance(v, str) and k in PROVIDER_LABEL:
                    found.setdefault(k, v)
                else:
                    walk(v, k if k in PROVIDER_LABEL else prov)
        elif isinstance(node, list):
            for v in node:
                walk(v, provider)

    walk(doc)
    return found


def cited_count(doc: dict[str, Any]) -> float:
    m = metric(doc.get("metrics"), "correctly_cited")
    return round(m["value"] * m["n"]) if m else -1


def test_runs(cfg: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], str]:
    """(provider -> headline column, provider -> all its test-run docs, source note)."""
    by_prov: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(RESULTS.glob("*.json")):
        doc = load_json(path)
        if (
            doc
            and doc.get("split") == "test"
            and not doc.get("placeholder")
            and isinstance(doc.get("metrics"), dict)
        ):
            doc["_file"] = rel(path)
            by_prov.setdefault(str(doc.get("provider")), []).append(doc)
    files = sorted({d["_file"] for docs in by_prov.values() for d in docs})
    named = headline_names()

    for path in (RESULTS / "latest.json", WEB_LATEST):
        doc = load_json(path)
        if doc and not doc.get("placeholder") and doc.get("metrics"):
            cols: dict[str, dict[str, Any]] = {}
            for row in doc["metrics"]:
                for prov, v in (row.get("by_provider") or {}).items():
                    cols.setdefault(prov, {"metrics": {}, "doc": None, "run_id": None})["metrics"][
                        row["key"]
                    ] = v
            for prov, col in cols.items():
                col["run_id"] = (doc.get("run_ids") or {}).get(prov) or named.get(prov)
                # the exported run's own file (pins, refusals) when docs/results holds it
                col["doc"] = next(
                    (d for d in by_prov.get(prov, []) if d.get("run_id") == col["run_id"]), None
                )
                col["model"], col["pinned_in_run"] = model_of(col["doc"], prov, cfg)
            note = f"`{rel(path)}`" + (
                f", exported from {', '.join(f'`{f}`' for f in files)}" if files else ""
            )
            return cols, by_prov, note

    cols = {}
    for prov, docs in by_prov.items():
        valid = [d for d in docs if not d.get("invalid")] or docs
        pick = next((d for d in valid if d.get("run_id") == named.get(prov)), None)
        if pick is None:
            ranked = sorted(valid, key=lambda d: (cited_count(d), str(d.get("run_id"))))
            pick = ranked[(len(ranked) - 1) // 2]
        model, pinned = model_of(pick, prov, cfg)
        cols[prov] = {
            "metrics": pick["metrics"],
            "doc": pick,
            "run_id": pick.get("run_id"),
            "model": model,
            "pinned_in_run": pinned,
        }
    return cols, by_prov, ", ".join(f"`{f}`" for f in files)


# --- formatting ----------------------------------------------------------------------------------------------


def fmt(v: dict[str, Any] | None, kind: str) -> str:
    if not v:
        return DASH

    def one(x: Any) -> str:
        if x is None:
            return "?"
        return f"{100 * x:.1f}" if kind in ("rate", "citation_rate") else f"{x:.3f}"

    unit = "%" if kind in ("rate", "citation_rate") else ""
    count = ""
    if kind == "rate":
        count = f", {round(v['value'] * v['n'])} of {v['n']}"
    elif kind == "citation_rate":
        # citations failing re-verification / all raw citations; n is the answered items (the bootstrap unit)
        count = f", n = {v['n']} answered"
    else:
        count = f", n = {v['n']}"
    return f"{one(v['value'])}{unit} ({one(v['ci_low'])}–{one(v['ci_high'])}{count})"


def provider_order(cols: dict[str, Any], headline: str) -> list[str]:
    rest = sorted(p for p in cols if p != headline)
    return ([headline] if headline in cols else []) + rest


def test_table(cfg: dict[str, Any]) -> list[str]:
    headline = str(cfg.get("eval", {}).get("headline_provider", "ollama"))
    cols, all_runs, source = test_runs(cfg)
    provs = provider_order({**{p: 1 for p in PROVIDER_LABEL}, **cols}, headline)
    out = ["### Test split (headline)", ""]
    if not cols:
        out += [
            (
                "Not run yet. The test split runs only after the `eval-freeze` tag, three times per provider; this "
                'table is then filled from the results files by `make readme`. Until then every cell is "—".'
            ),
            "",
        ]
    head = (
        "| Metric | "
        + " | ".join(f"{PROVIDER_LABEL.get(p, p)}{' · headline' if p == headline else ''}" for p in provs)
        + " |"
    )
    out += [head, "|---|" + "---:|" * len(provs)]
    rows = list(ROWS)
    if any((c.get("doc") or {}).get("judge_run") and metric(c["metrics"], JUDGED[0]) for c in cols.values()):
        rows.append(JUDGED)
    for key, label, kind in rows:
        cells = [fmt(metric(cols[p]["metrics"], key) if p in cols else None, kind) for p in provs]
        if key.startswith("slice.") and all(c == DASH for c in cells):
            continue
        out.append(f"| {label} | " + " | ".join(cells) + " |")
    out.append("")
    out.append("| Run | " + " | ".join(PROVIDER_LABEL.get(p, p) for p in provs) + " |")
    out.append("|---|" + "---|" * len(provs))
    model_cells = []
    for p in provs:
        if p in cols:
            model_cells.append(
                f"`{cols[p]['model']}`" + ("" if cols[p]["pinned_in_run"] else " (pinned setting)")
            )
        else:
            model_cells.append(f"`{model_of(None, p, cfg)[0]}` (pinned setting)")
    out.append("| Model | " + " | ".join(model_cells) + " |")
    out.append(
        "| Headline run | "
        + " | ".join(f"`{cols[p]['run_id']}`" if p in cols and cols[p]["run_id"] else DASH for p in provs)
        + " |"
    )
    spread = []
    for p in provs:
        docs = all_runs.get(p) or []
        counts = sorted(int(cited_count(d)) for d in docs if cited_count(d) >= 0)
        spread.append(f"{len(docs)} runs, correctly cited {counts[0]}–{counts[-1]}" if counts else DASH)
    out.append("| All test runs | " + " | ".join(spread) + " |")
    refusal = []
    for p in provs:
        r = ((cols.get(p) or {}).get("doc") or {}).get("refusals_by_reason")
        refusal.append(", ".join(f"{k} {v}" for k, v in sorted(r.items())) if isinstance(r, dict) else DASH)
    out.append("| Refusals by reason | " + " | ".join(refusal) + " |")
    out.append("")
    if cols:
        out.append(f"Source: {source}.")
        out.append("")
    return out


def dev_section() -> list[str]:
    run = load_json(RESULTS / "dev_run.json")
    arms = load_json(RESULTS / "dev_arms.json")
    curve = load_json(RESULTS / "dev_refusal_curve.json")
    out = ["### Dev split (tuning only, never a headline)", ""]
    if arms and not arms.get("placeholder"):
        ch, st = arms.get("chosen") or {}, arms.get("starting") or {}
        best = next(
            (
                r
                for r in arms.get("rows", [])
                if r.get("rrf_k") == ch.get("rrf_k")
                and r.get("anchor") == ch.get("anchor")
                and r.get("bm25") == ch.get("bm25")
            ),
            None,
        )
        start = next((r for r in arms.get("rows", []) if r.get("starting")), None)
        out.append(
            f"- Retrieval grid ({len(arms.get('rows', []))} settings, `docs/results/dev_arms.json`): chosen RRF k "
            f"{ch.get('rrf_k')}, weights anchor {ch.get('anchor')} / BM25 {ch.get('bm25')} / dense {ch.get('dense')}; "
            f"MRR@10 {fmt(metric(best, 'mrr_at_10'), 'score')} against {fmt(metric(start, 'mrr_at_10'), 'score')} "
            f"for the starting RRF k {st.get('rrf_k')}. Retrieval only, no model."
        )
    if curve and not curve.get("placeholder"):
        c = curve.get("chosen") or {}
        out.append(
            f"- Refusal threshold (`docs/results/dev_refusal_curve.json`): grade_low_min {c.get('grade_low_min')}, "
            f"retrieval-stage refusal accuracy {100 * c.get('refusal_accuracy', 0):.1f}% "
            f"({c.get('refused_unanswerable')} of {curve.get('n_unanswerable')}) at "
            f"{100 * c.get('false_refusal_rate', 0):.1f}% false refusals ({c.get('refused_answerable')} of "
            f"{curve.get('n_answerable')})."
        )
    if run and not run.get("placeholder"):
        m = run.get("metrics") or {}
        status = "**invalid**" if run.get("invalid") else "valid"
        model = (run.get("pins") or {}).get("model") or DASH
        out.append(
            f"- Last full dev run (`docs/results/dev_run.json`, `{run.get('run_id')}`): provider "
            f"{run.get('provider')}, model `{model}`, {run.get('n_items')} items, status {status} "
            f"({100 * (run.get('failed_share') or 0):.1f}% failed items; the limit is 5%)."
        )
        parts = [
            f"MRR@10 {fmt(metric(m, 'mrr_at_10'), 'score')}",
            f"correctly cited {fmt(metric(m, 'correctly_cited'), 'rate')}",
            f"refusal accuracy {fmt(metric(m, 'refusal_accuracy'), 'rate')}",
            f"false refusals {fmt(metric(m, 'false_refusal_rate'), 'rate')}",
        ]
        out.append("  " + "; ".join(parts) + ".")
    if len(out) == 2:
        out.append(f"- {DASH}")
    out.append("")
    return out


def provenance(cfg: dict[str, Any]) -> list[str]:
    frozen = tag_commit("testset-de_v1-frozen")
    freeze = tag_commit("eval-freeze")
    # sha256 of the lock file itself (the commitment the tag message names), not of a split file
    lock = hashlib.sha256(LOCK.read_bytes()).hexdigest() if LOCK.is_file() else None
    n_test = 0
    if TEST_RUNS.is_file():
        n_test = sum(1 for ln in TEST_RUNS.read_text(encoding="utf-8").splitlines() if ln.strip())
    headline = str(cfg.get("eval", {}).get("headline_provider", DASH))
    human = DASH
    if HUMAN_SUBSET.is_file():
        with HUMAN_SUBSET.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        human = f"{sum(1 for r in rows if (r.get('verdict') or '').strip())} of {len(rows)}"
    return [
        (
            f"- Test items: LLM-drafted, reviewed with an AI coding assistant, code-checked; {human} human-checked "
            "([`eval/LABELLING.md`](eval/LABELLING.md))."
        ),
        (
            f"- Pre-registration: [`eval/PREREGISTRATION.md`](eval/PREREGISTRATION.md). Test set frozen at tag "
            f"`testset-de_v1-frozen` ({f'commit `{frozen}`' if frozen else 'not found'}), `de_v1.lock` sha256 "
            f"`{lock[:12] + '…' if lock else DASH}`."
        ),
        (
            f"- Tuning closed at tag `eval-freeze`: {f'commit `{freeze}`' if freeze else 'not set yet'}. "
            f"Headline provider (settings): {PROVIDER_LABEL.get(headline, headline)}."
        ),
        f"- Test-split executions recorded in `eval/test_runs.jsonl`: {n_test}.",
        (
            "- Every value is the point estimate with its 95% percentile-bootstrap interval (10,000 resamples) and its "
            "n. Tuning attempts and deviations are logged in [`docs/eval.md`](docs/eval.md)."
        ),
        "",
    ]


def block() -> str:
    cfg = settings()
    lines = [
        "<!-- generated by `make readme` (scripts/readme_numbers.py) from docs/results; do not edit -->",
        "",
    ]
    lines += test_table(cfg) + dev_section() + provenance(cfg)
    return "\n".join(lines).rstrip() + "\n"


def render(readme: str) -> str:
    a, b = readme.find(START), readme.find(END)
    if a < 0 or b < a:
        raise SystemExit(f"README.md needs the markers {START} and {END}")
    return readme[: a + len(START)] + "\n" + block() + readme[b:]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if README.md is not up to date")
    ap.add_argument("--print", dest="show", action="store_true", help="print the block only")
    args = ap.parse_args()
    if args.show:
        sys.stdout.write(block())
        return 0
    current = README.read_text(encoding="utf-8")
    new = render(current)
    if args.check:
        if new != current:
            print("README numbers are stale: run `make readme`", file=sys.stderr)
            return 1
        print("README numbers: up to date")
        return 0
    if new != current:
        README.write_text(new, encoding="utf-8")
        print("README.md: numbers block rewritten")
    else:
        print("README.md: numbers block already up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
