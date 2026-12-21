"""Test-set metrics (plan 10.5), frozen in eval/PREREGISTRATION.md. Never imports src/footnote.

Inputs:
- `--items`: a split file (public form, e.g. eval/testset/de_v1/test.jsonl). Gold quotes are resolved from the
  local corpus by offsets and checked against `quote_sha256` (eval/tools/items.py).
- `--results`: one JSON object per item, written by the eval run (the frozen input contract):
  `{"item_id", "status": "answered"|"partial"|"refused"|"failed", "refusal_reason": "code"|"grade"|"model"|
  "verify"|null, "retrieved": [{"rank", "file", "pages": [int], "text"}] (fused top 10 leaves, rank 1 first),
  "citations": [{"file", "page", "quote"}] (raw citations, before any cut), "judge_score": 1-5|null}`.
  An item missing from the results counts as `failed`.

Outputs (`--out DIR`): `metrics.json` and `items.jsonl`, canonical JSON (sorted keys, compact separators, floats
rounded to 6 dp), so a rescore is byte-identical.

Definitions (content tokens = eval.tools.text.content_tokens, distinct):
- target: each gold entry; its alternatives are itself plus the alt_gold entries with `alt_for` = its index.
- relevant leaf (quote level): leaf file = alternative file and the leaf holds >= 60% of the alternative quote's
  content tokens. Page level: leaf file = alternative file and the page sets overlap.
- MRR@10: 1 / rank of the first leaf relevant to any target in the top 10, else 0.
- Recall@k: share of targets with a relevant leaf in the top k.
- nDCG@10: binary; a leaf gains 1 when it is relevant to a target not credited at a higher rank (each target once);
  IDCG = sum over min(#targets, 10) ranks.
- citation verified: the file is a corpus file and squash(quote) is in squash(text of `page`, or `page` + next
  page) in raw or layout pdftotext mode.
- correctly cited: status answered or partial; every raw citation verified; at least one citation in an
  alternative's file whose content tokens overlap that alternative's quote by >= 50% of the shorter one.
- refused: status refused. Failed and partial count as not refused.
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from eval.tools import bootstrap, items
from eval.tools import text as T

RELEVANT_MIN = 0.60
CITE_OVERLAP_MIN = 0.50
TOP_K = 10
MAX_FAILED_SHARE = 0.05
ANSWERED = {"answered", "partial"}
REASONS = ("code", "grade", "model", "verify")
TARGETS = {
    "recall_at_5": 0.85,
    "exact_citation": 0.95,
    "refusal_accuracy": 0.90,
    "false_refusal_rate_max": 0.05,
}

PageFn = Callable[[str, int, str], str]


def canonical(obj: Any) -> str:
    """Canonical JSON (plan 10.8): sorted keys, compact separators, floats rounded to 6 dp."""

    def r(x: Any) -> Any:
        if isinstance(x, float):
            return round(x, 6)
        if isinstance(x, dict):
            return {k: r(v) for k, v in x.items()}
        if isinstance(x, list):
            return [r(v) for v in x]
        return x

    return json.dumps(r(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _tokset(text: str) -> set[str]:
    return set(T.content_tokens(text))


def coverage(quote: str, leaf_text: str) -> float:
    q = _tokset(quote)
    return len(q & _tokset(leaf_text)) / len(q) if q else 0.0


def overlap_shorter(a: str, b: str) -> float:
    x, y = _tokset(a), _tokset(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def targets(item: dict[str, Any], quotes: dict[int, str]) -> list[list[dict[str, Any]]]:
    """Per gold entry: its alternatives (gold first), each with its resolved `quote`."""
    gold, alt = item.get("gold") or [], item.get("alt_gold") or []
    out: list[list[dict[str, Any]]] = []
    for i, g in enumerate(gold):
        alts = [dict(g, quote=quotes[i])]
        for j, a in enumerate(alt):
            if a.get("alt_for", 0) == i:
                alts.append(dict(a, quote=quotes[len(gold) + j]))
        out.append(alts)
    return out


def resolve_quotes(item: dict[str, Any]) -> dict[int, str]:
    """Gold and alt_gold quotes from the corpus by offsets; raises if a hash does not match."""
    out = {}
    for i, g in enumerate(items.all_gold(item)):
        q = items.resolve_quote(g)
        if T.sha256_text(q) != g["quote_sha256"]:
            raise ValueError(f"{item['id']}: gold[{i}] does not match quote_sha256 (corpus drift?)")
        out[i] = q
    return out


def retrieval_scores(tgts: list[list[dict[str, Any]]], leaves: list[dict[str, Any]]) -> dict[str, float]:
    top = sorted(leaves, key=lambda x: x["rank"])[:TOP_K]

    def rel(leaf: dict[str, Any], alt: dict[str, Any]) -> bool:
        return (
            leaf.get("file") == alt["file"] and coverage(alt["quote"], leaf.get("text") or "") >= RELEVANT_MIN
        )

    def rel_page(leaf: dict[str, Any], alt: dict[str, Any]) -> bool:
        return leaf.get("file") == alt["file"] and bool(set(leaf.get("pages") or []) & set(alt["pages"]))

    def first_rank(fn: Callable[[dict, dict], bool]) -> float:
        for r, leaf in enumerate(top, 1):
            if any(fn(leaf, a) for alts in tgts for a in alts):
                return 1.0 / r
        return 0.0

    def recall(k: int) -> float:
        hit = sum(1 for alts in tgts if any(rel(leaf, a) for leaf in top[:k] for a in alts))
        return hit / len(tgts)

    credited: set[int] = set()
    dcg = 0.0
    for r, leaf in enumerate(top, 1):
        for t, alts in enumerate(tgts):
            if t not in credited and any(rel(leaf, a) for a in alts):
                credited.add(t)
                dcg += 1 / math.log2(r + 1)
                break
    idcg = sum(1 / math.log2(r + 1) for r in range(1, min(len(tgts), TOP_K) + 1))
    return {
        "mrr_at_10": first_rank(rel),
        "recall_at_5": recall(5),
        "recall_at_10": recall(10),
        "ndcg_at_10": dcg / idcg if idcg else 0.0,
        "page_mrr_at_10": first_rank(rel_page),
    }


def citation_verified(c: dict[str, Any], page_fn: PageFn) -> bool:
    file, page, quote = c.get("file"), c.get("page"), c.get("quote") or ""
    if file not in T.manifest() or not isinstance(page, int) or page < 1 or not T.squash(quote):
        return False
    for mode in ("raw", "layout"):
        here = page_fn(file, page, mode)
        if T.verbatim(quote, here) or T.verbatim(quote, here + "\n" + page_fn(file, page + 1, mode)):
            return True
    return False


def score_item(
    item: dict[str, Any], res: dict[str, Any] | None, page_fn: PageFn, quotes: dict[int, str]
) -> dict:
    res = res or {"status": "failed", "retrieved": [], "citations": []}
    status = res.get("status", "failed")
    out: dict[str, Any] = {
        "id": item["id"],
        "type": item["type"],
        "language": item["language"],
        "answerable": item["answerable"],
        "status": status,
        "refused": status == "refused",
        "failed": status == "failed",
        "refusal_reason": res.get("refusal_reason") if status == "refused" else None,
    }
    cits = res.get("citations") or []
    ver = [citation_verified(c, page_fn) for c in cits] if status in ANSWERED else []
    out["n_citations"] = len(ver)
    out["n_citations_failed"] = sum(1 for v in ver if not v)
    if item["answerable"]:
        tgts = targets(item, quotes)
        out.update(retrieval_scores(tgts, res.get("retrieved") or []))
        hit = any(
            c.get("file") == a["file"]
            and overlap_shorter(c.get("quote") or "", a["quote"]) >= CITE_OVERLAP_MIN
            for c in cits
            for alts in tgts
            for a in alts
        )
        out["correctly_cited"] = status in ANSWERED and all(ver) and hit
        js = res.get("judge_score")
        out["judge_score"] = js
        out["judged_correct"] = (js is not None and js >= 4) if status in ANSWERED else False
    return out


def _flags(rows: list[dict[str, Any]], key: str) -> list[float]:
    return [1.0 if r[key] else 0.0 for r in rows]


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ans = [r for r in rows if r["answerable"]]
    una = [r for r in rows if not r["answerable"]]
    answered_ans = [r for r in ans if r["status"] in ANSWERED]
    answered = [r for r in rows if r["status"] in ANSWERED]
    m: dict[str, Any] = {}
    for k in ("mrr_at_10", "recall_at_5", "recall_at_10", "ndcg_at_10", "page_mrr_at_10"):
        m[k] = bootstrap.mean_ci([r[k] for r in ans])
    m["correctly_cited"] = bootstrap.mean_ci(_flags(ans, "correctly_cited"))
    m["exact_citation"] = bootstrap.mean_ci(_flags(answered_ans, "correctly_cited"))
    m["fabricated_quote_rate"] = bootstrap.ratio_ci(
        [r["n_citations_failed"] for r in answered], [r["n_citations"] for r in answered]
    )
    m["refusal_accuracy"] = bootstrap.mean_ci(_flags(una, "refused"))
    m["refusal_accuracy_by_code_U1"] = bootstrap.mean_ci(
        _flags([r for r in una if r["type"] == "U1"], "refused")
    )
    m["refusal_accuracy_by_evidence_U2_U3"] = bootstrap.mean_ci(
        _flags([r for r in una if r["type"] in {"U2", "U3"}], "refused")
    )
    m["refusals_by_reason"] = {k: sum(1 for r in una if r["refusal_reason"] == k) for k in REASONS}
    m["false_refusal_rate"] = bootstrap.mean_ci(_flags(ans, "refused"))
    m["failed_rate_answerable"] = bootstrap.mean_ci(_flags(ans, "failed"))
    m["answer_correctness_answered"] = bootstrap.mean_ci(_flags(answered_ans, "judged_correct"))
    m["answer_correctness_all"] = bootstrap.mean_ci(_flags(ans, "judged_correct"))
    m["judge_run"] = any(r.get("judge_score") is not None for r in ans)
    return m


def compute(
    split_items: list[dict[str, Any]],
    results: dict[str, dict[str, Any]],
    page_fn: PageFn = T.page_text,
    quotes: dict[str, dict[int, str]] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Per-item rows and the metrics document. `quotes` (id -> index -> quote) skips corpus resolution (tests)."""
    rows = []
    for it in sorted(split_items, key=lambda x: x["id"]):
        q = quotes.get(it["id"], {}) if quotes is not None else resolve_quotes(it)
        rows.append(score_item(it, results.get(it["id"]), page_fn, q))
    failed_share = sum(r["failed"] for r in rows) / len(rows) if rows else 0.0
    doc = {
        "n_items": len(rows),
        "n_answerable": sum(r["answerable"] for r in rows),
        "n_unanswerable": sum(not r["answerable"] for r in rows),
        "failed_share": failed_share,
        "invalid": failed_share > MAX_FAILED_SHARE,
        "metrics": aggregate(rows),
        "by_type": {
            t: {
                "n": len(rs),
                **(
                    {"mrr_at_10": bootstrap.mean_ci([r["mrr_at_10"] for r in rs])}
                    if rs[0]["answerable"]
                    else {}
                ),
            }
            for t in sorted({r["type"] for r in rows})
            for rs in [[r for r in rows if r["type"] == t]]
        },
        "targets": TARGETS,
        "definitions": "eval/PREREGISTRATION.md (frozen with tag testset-de_v1-frozen)",
        "bootstrap": {
            "resamples": bootstrap.N_RESAMPLES,
            "seed": bootstrap.SEED,
            "method": "percentile, PCG64",
        },
    }
    return doc, rows


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--items", required=True, type=Path)
    ap.add_argument("--results", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--subset", type=Path, help="optional file with one item id per line")
    a = ap.parse_args()
    split_items = load_jsonl(a.items)
    if a.subset:
        keep = {ln.strip() for ln in a.subset.read_text(encoding="utf-8").splitlines() if ln.strip()}
        split_items = [it for it in split_items if it["id"] in keep]
    results = {r["item_id"]: r for r in load_jsonl(a.results)}
    doc, rows = compute(split_items, results)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "metrics.json").write_text(canonical(doc) + "\n", encoding="utf-8")
    (a.out / "items.jsonl").write_text("".join(canonical(r) + "\n" for r in rows), encoding="utf-8")
    m = doc["metrics"]
    for k in ("mrr_at_10", "correctly_cited", "refusal_accuracy", "false_refusal_rate"):
        v = m[k]
        print(f"{k}: {v['value']} (95% CI {v['lo']}-{v['hi']}, n={v['n']})")
    if doc["invalid"]:
        print(f"run INVALID: failed share {doc['failed_share']:.3f} > {MAX_FAILED_SHARE}")


if __name__ == "__main__":
    main()
