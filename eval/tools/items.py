"""Item schema and the per-item code checks for de_v1 (plan 10.1 fields, 10.2 step 4, 12.3).

Two forms of the same item:
- private (git-ignored `eval/private/de_v1/*.jsonl`): gold entries carry the canonical `quote`, and every item
  carries its `reference_answer`.
- public (`eval/testset/de_v1/{dev,test}.jsonl`): gold entries carry `file, pages, anchor, char_start, char_end,
  quote_sha256, excerpt` (+ `mode`, `alt_for`), never `quote`; `reference_answer` only when every gold and
  alt_gold file is redistributable.

`char_start`/`char_end` index normalise(pdftotext text of pages[0]) (eval/tools/text.py).
"""

from __future__ import annotations

import re
from typing import Any

from eval.tools import anchor_regex
from eval.tools import text as T

TYPE_COUNTS = {"A1": 34, "A2": 60, "A3": 20, "A4": 20, "A5": 6, "A6": 20, "U1": 14, "U2": 20, "U3": 6}
ANSWERABLE_TYPES = frozenset(t for t in TYPE_COUNTS if t.startswith("A"))
EXCERPT_MAX = 200
QUOTE_WORDS = (8, 60)
QUOTE_WORDS_TABLE = (5, 60)  # A3 table rows are shorter than sentences (LABELLING.md)
A2_MAX_SHARE = 0.5
_ID = re.compile(r"^de1-[AU]\d-\d{3}$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
GOLD_PUBLIC_KEYS = {
    "file",
    "pages",
    "anchor",
    "char_start",
    "char_end",
    "quote_sha256",
    "excerpt",
    "mode",
    "alt_for",
}


def excerpt(quote: str) -> str:
    """At most 200 characters of the canonical quote (cut on a word boundary, marked with an ellipsis)."""
    if len(quote) <= EXCERPT_MAX:
        return quote
    cut = quote[: EXCERPT_MAX - 1].rsplit(" ", 1)[0]
    return cut + "…"


def all_gold(item: dict[str, Any]) -> list[dict[str, Any]]:
    return list(item.get("gold") or []) + list(item.get("alt_gold") or [])


def is_redistributable_item(item: dict[str, Any]) -> bool:
    return all(T.redistributable(g["file"]) for g in all_gold(item))


def to_public(item: dict[str, Any]) -> dict[str, Any]:
    """Public form of a private item (module docstring). Key order is fixed for canonical files."""

    def pub(g: dict[str, Any]) -> dict[str, Any]:
        out = {k: g[k] for k in ("file", "pages", "anchor", "char_start", "char_end", "quote_sha256")}
        out["excerpt"] = excerpt(g["quote"]) if "quote" in g else g["excerpt"]
        if g.get("mode", "raw") != "raw":
            out["mode"] = g["mode"]
        if "alt_for" in g:
            out["alt_for"] = g["alt_for"]
        return out

    out: dict[str, Any] = {
        "id": item["id"],
        "question": item["question"],
        "language": item["language"],
        "type": item["type"],
        "answerable": item["answerable"],
        "group": item.get("group", ""),
        "gold": [pub(g) for g in item.get("gold") or []],
        "alt_gold": [pub(g) for g in item.get("alt_gold") or []],
    }
    if item["answerable"] and is_redistributable_item(item):
        out["reference_answer"] = item.get("reference_answer") or ""
    out.update(
        {
            "family": item["family"],
            "drafted_by": item["drafted_by"],
            "checked_by": item["checked_by"],
        }
    )
    for k in ("multi_hop", "law"):
        if item.get(k):
            out[k] = item[k]
    return out


def validate(item: dict[str, Any], public: bool = True) -> list[str]:
    """Schema errors of one item (empty list = valid)."""
    err: list[str] = []
    req = ["id", "question", "language", "type", "answerable", "group", "gold", "alt_gold", "family"]
    req += ["drafted_by", "checked_by"]
    for k in req:
        if k not in item:
            err.append(f"missing {k}")
    if err:
        return err
    if not _ID.match(item["id"]):
        err.append("bad id")
    if not isinstance(item["question"], str) or not 10 <= len(item["question"]) <= 600:
        err.append("question length")
    if item["language"] not in {"de", "en"}:
        err.append("language")
    if item["type"] not in TYPE_COUNTS:
        err.append("type")
    if item["answerable"] is not (item["type"] in ANSWERABLE_TYPES):
        err.append("answerable does not match type")
    if item["family"] not in {"A", "B", "C", "-"}:
        err.append("family")
    if not isinstance(item["checked_by"], list) or not item["checked_by"]:
        err.append("checked_by")
    if public and not item["group"]:
        err.append("group")
    gold, alt = item["gold"], item["alt_gold"]
    if not isinstance(gold, list) or not isinstance(alt, list):
        return err + ["gold/alt_gold not lists"]
    if item["answerable"] and not gold:
        err.append("answerable item without gold")
    if not item["answerable"] and (gold or alt):
        err.append("unanswerable item with gold")
    for i, g in enumerate(gold + alt):
        err += [f"gold[{i}] {e}" for e in _validate_gold(g, public, is_alt=i >= len(gold), n_gold=len(gold))]
    if item["type"] == "A1" and gold and not gold[0]["anchor"]:
        err.append("A1 without anchor")
    if public and "reference_answer" in item and not is_redistributable_item(item):
        err.append("reference_answer on a fetch-only item")
    return err


def _validate_gold(g: dict[str, Any], public: bool, is_alt: bool, n_gold: int) -> list[str]:
    err = []
    for k in ("file", "pages", "anchor", "char_start", "char_end", "quote_sha256"):
        if k not in g:
            err.append(f"missing {k}")
    if err:
        return err
    row = T.manifest().get(g["file"])
    if row is None:
        return ["unknown file"]
    if row["doc_id"] in T.EXCLUDED_DOCS or row["searchable"].strip() != "yes":
        err.append("excluded or unsearchable document")
    pages = g["pages"]
    if not (isinstance(pages, list) and pages and all(isinstance(p, int) and p >= 1 for p in pages)):
        err.append("pages")
    elif max(pages) > int(row["pages"]):
        err.append("page past the end")
    if not (
        isinstance(g["char_start"], int)
        and isinstance(g["char_end"], int)
        and g["char_start"] < g["char_end"]
    ):
        err.append("offsets")
    if not _SHA.match(str(g["quote_sha256"])):
        err.append("quote_sha256")
    if g.get("mode", "raw") not in {"raw", "layout"}:
        err.append("mode")
    if public:
        if "quote" in g:
            err.append("quote in public form")
        if not isinstance(g.get("excerpt"), str) or not 0 < len(g["excerpt"]) <= EXCERPT_MAX:
            err.append("excerpt")
        extra = set(g) - GOLD_PUBLIC_KEYS
        if extra:
            err.append(f"unknown keys {sorted(extra)}")
    elif not isinstance(g.get("quote"), str):
        err.append("quote missing in private form")
    if is_alt and not (isinstance(g.get("alt_for", 0), int) and 0 <= g.get("alt_for", 0) < max(n_gold, 1)):
        err.append("alt_for")
    return err


def locate_gold(file: str, page: int, quote: str, modes: tuple[str, ...] = ("raw", "layout")) -> dict | None:
    """Find a quote on a page; returns a gold entry (private form) with canonical offsets, or None."""
    for mode in modes:
        norm = T.norm_page(file, page, mode)
        span = T.locate(quote, norm)
        if span:
            canon = norm[span[0] : span[1]]
            return {
                "file": file,
                "pages": [page],
                "anchor": "",
                "char_start": span[0],
                "char_end": span[1],
                "quote_sha256": T.sha256_text(canon),
                "quote": canon,
                "mode": mode,
            }
    return None


def resolve_quote(g: dict[str, Any]) -> str:
    """Canonical quote text from the local corpus by offsets (hydration)."""
    norm = T.norm_page(g["file"], g["pages"][0], g.get("mode", "raw"))
    return norm[g["char_start"] : g["char_end"]]


def code_check(item: dict[str, Any]) -> list[str]:
    """The frozen code checks (plan 10.2 step 4) on a private or public item; empty list = pass.

    For each gold/alt_gold entry: the offsets resolve to text whose sha256 is `quote_sha256`; that text is
    verbatim on the stated page; word count within bounds (gold only); the anchor matches (anchor_regex).
    A2: the question names no anchor and shares at most 50% of its content words with the gold quote.
    """
    err: list[str] = []
    lo, hi = QUOTE_WORDS_TABLE if item["type"] == "A3" else QUOTE_WORDS
    for i, g in enumerate(all_gold(item)):
        try:
            canon = resolve_quote(g)
        except FileNotFoundError as e:
            err.append(f"gold[{i}] {e}")
            continue
        if T.sha256_text(canon) != g["quote_sha256"]:
            err.append(f"gold[{i}] offsets do not resolve to quote_sha256")
            continue
        if "quote" in g and g["quote"] != canon:
            err.append(f"gold[{i}] stored quote differs from page text")
        if not T.verbatim(canon, T.page_text(g["file"], g["pages"][0], g.get("mode", "raw"))):
            err.append(f"gold[{i}] not verbatim on page")
        if i < len(item.get("gold") or []) and not lo <= T.word_count(canon) <= hi:
            err.append(f"gold[{i}] quote has {T.word_count(canon)} words")
        if g["anchor"] and not anchor_regex.check(g["anchor"], g["file"], g["pages"][0]):
            err.append(f"gold[{i}] anchor does not match page")
    if item["type"] == "A2":
        named = [
            a for a in anchor_regex.find_all(item["question"]) if a.kind in {"§", "Art.", "Rn.", "Section"}
        ]
        if named:
            err.append("A2 question names an anchor")
        if item.get("gold") and "quote" in item["gold"][0]:
            share = content_share(item["question"], item["gold"][0]["quote"])
            if share > A2_MAX_SHARE:
                err.append(f"A2 content-word share {share:.2f} > {A2_MAX_SHARE}")
    return err


def content_share(question: str, passage: str) -> float:
    """Share of the question's distinct content tokens that also occur in the passage."""
    q = set(T.content_tokens(question))
    if not q:
        return 0.0
    return len(q & set(T.content_tokens(passage))) / len(q)
