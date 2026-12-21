"""One eval result row per item, in the frozen input contract of `eval/tools/metrics.py` (PREREGISTRATION 3).

A row is built from the StageRecords of one stateless `run_query`:
`{"item_id", "status", "refusal_reason", "retrieved", "citations", "judge_score"}`.

- `retrieved`: the fused top 10 leaves from the Q4 fuse detail (rank 1 first) with `file`, `pages` and leaf `text`.
  The list keeps every rank: a leaf that cannot be read back gets `file: null`, so later ranks never move up.
- `citations`: the model's raw citations from the Q7 reply, before any cut by `answer/verify.py`. The file comes from
  the cited context block; the page is the one verify located the quote on, else the block's first page.
- `refusal_reason`: the pipeline reason mapped to the four preregistered buckets (code, grade, model, verify).

Retrieval-only runs stop after Q4. Their status is `refused` when the retrieval stage already refuses (a law not in
scope at Q2, grade `none` at Q4) and `answered` otherwise, so refusal accuracy and false refusals of such a run
measure the retrieval-stage refusals only. Their generation metrics carry no meaning and are never exported.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

# (file, page_start, page_end, text) of one leaf, or None when it cannot be read back.
Leaf = tuple[str, int, int, str]
LeafLookup = Callable[[str, int], Leaf | None]

REASONS = {
    "code:law_not_in_scope": "code",
    "code:no_evidence": "grade",
    "model": "model",
    "verify:none_backed": "verify",
}


def _get(rec: Any, key: str) -> Any:
    return rec.get(key) if isinstance(rec, dict) else getattr(rec, key, None)


def stage_detail(stages: Sequence[Any], name: str) -> dict[str, Any] | None:
    """The `detail` of the named stage (StageRecord objects or their JSON dicts); None when absent or skipped."""
    for rec in stages:
        if _get(rec, "name") == name:
            return _get(rec, "detail")
    return None


def map_reason(reason: Any) -> str | None:
    if reason is None:
        return None
    value = getattr(reason, "value", reason)
    return REASONS.get(str(value), "model")


def retrieved(stages: Sequence[Any], top_k: int, lookup: LeafLookup) -> list[dict[str, Any]]:
    fd = stage_detail(stages, "fuse")
    if not fd:
        return []
    out = []
    for hit in (fd.get("fused") or [])[:top_k]:
        leaf = lookup(str(hit["document_id"]), int(hit["ordinal"]))
        if leaf is None:
            out.append(
                {"rank": hit["rank"], "chunk_id": hit["chunk_id"], "file": None, "pages": [], "text": ""}
            )
            continue
        file, p0, p1, text = leaf
        out.append(
            {
                "rank": hit["rank"],
                "chunk_id": hit["chunk_id"],
                "file": file,
                "pages": list(range(p0, max(p0, p1) + 1)),
                "text": text,
            }
        )
    return out


def raw_citations(stages: Sequence[Any]) -> list[dict[str, Any]]:
    gen = stage_detail(stages, "generate")
    reply = (gen or {}).get("reply")
    if not reply:
        return []
    passages = {p["label"]: p for p in (stage_detail(stages, "select") or {}).get("passages", [])}
    checks = {c["n"]: c for c in (stage_detail(stages, "verify") or {}).get("checks", [])}
    out = []
    for c in reply.get("citations") or []:
        p = passages.get(c.get("source"))
        chk = checks.get(c.get("n")) or {}
        page = chk.get("page") or (p["page_start"] if p else None)
        out.append({"file": p["file"] if p else None, "page": page, "quote": c.get("quote") or ""})
    return out


def grade_info(stages: Sequence[Any]) -> dict[str, Any] | None:
    """Q4 grade (signal, anchor_hit, grade) or None when the query never reached Q4."""
    fd = stage_detail(stages, "fuse")
    if not fd or not fd.get("grade"):
        return None
    g = fd["grade"]
    return {"grade": g.get("grade"), "signal": g.get("signal"), "anchor_hit": bool(g.get("anchor_hit"))}


def result_row(
    item_id: str,
    *,
    status: str,
    refusal_reason: Any,
    stages: Sequence[Any],
    top_k: int,
    lookup: LeafLookup,
    retrieval_only: bool,
) -> dict[str, Any]:
    """The metrics.py input row for one item."""
    reason = map_reason(refusal_reason)
    if retrieval_only and status != "failed":
        fd = stage_detail(stages, "fuse") or {}
        if status == "refused":
            pass
        elif fd.get("refusal"):
            status, reason = "refused", "grade"
        else:
            status, reason = "answered", None
    if status != "refused":
        reason = None
    return {
        "item_id": item_id,
        "status": status,
        "refusal_reason": reason,
        "retrieved": retrieved(stages, top_k, lookup),
        "citations": [] if retrieval_only else raw_citations(stages),
        "judge_score": None,
    }
