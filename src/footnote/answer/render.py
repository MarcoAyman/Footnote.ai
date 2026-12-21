"""Rendered answer + API citations (P4-B).

The answer text holds only backed sentences, each followed by its surviving citations renumbered 1..m in
first-use order ("[1][2]"). Sentences whose citations were all cut are returned apart (`unbacked`, shown under
"not from your documents"). Earlier turns are re-sent through `history_answer`: text + citation labels, never a
quote or passage.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from footnote.retrieve.model import (
    BoxPrecision,
    Citation,
    CitationCheck,
    Lang,
    Passage,
    QuoteBox,
    SentenceCheck,
)
from footnote.types import RefusalReason


def render_answer(
    sentences: Sequence[SentenceCheck],
    checks: Sequence[CitationCheck],
    *,
    language: Lang,
    prompts: dict[str, Any],
) -> tuple[str, list[str], dict[int, int]]:
    """Backed sentences joined, each followed by its surviving cites renumbered 1..m in first-use order as "[n]";
    -> (answer text, unbacked sentences, old n -> new n). Refused turns use `refusal_text[reason][language]`
    (`refusal_answer`); `with_unbacked` adds the "not from your documents" list for plain-text output."""
    surviving = {c.n for c in checks if c.code is None}
    renumber: dict[int, int] = {}
    parts: list[str] = []
    unbacked: list[str] = []
    for s in sentences:
        text = s.text.strip()
        if not s.backed:
            unbacked.append(text)
            continue
        marks = []
        for n in dict.fromkeys(s.cites):
            if n in surviving:
                renumber.setdefault(n, len(renumber) + 1)
                marks.append(f"[{renumber[n]}]")
        parts.append(f"{text} {''.join(marks)}" if marks else text)
    return " ".join(parts), unbacked, renumber


def refusal_answer(reason: RefusalReason | str, language: Lang, prompts: dict[str, Any]) -> str:
    """The answer of a refused turn: `refusal_text[reason][language]`."""
    return prompts["refusal_text"][str(RefusalReason(reason).value)][language]


def with_unbacked(answer: str, unbacked: Sequence[str], *, language: Lang, prompts: dict[str, Any]) -> str:
    """Plain-text answer for the CLI: the answer, then `unbacked_heading` + one "- sentence" line each."""
    if not unbacked:
        return answer
    lines = "\n".join(f"- {u}" for u in unbacked)
    head = prompts["unbacked_heading"][language]
    return f"{answer}\n\n{head}\n{lines}" if answer else f"{head}\n{lines}"


def citations(
    checks: Sequence[CitationCheck],
    renumber: dict[int, int],
    passages: Sequence[Passage],
    *,
    boxes: dict[int, Any],
    top_score: float | None,
    scores: Mapping[str, float] | None = None,
    sections: Mapping[str, str | None] | None = None,
) -> list[Citation]:
    """API Citation per surviving check (verified = True), ordered by new n.

    `boxes`: check n (the model's citation number) -> list of QuoteBox over every page the quote crosses, each with
    its `page` (as `verify.attach_boxes` returns it); the precision is the check's `box_precision`, else `word`.
    `score` = `Passage.score` and `section` = `Passage.anchor_section`; the overrides `scores` (fused RRF score by
    leaf chunk id, divided by `top_score`) and `sections` (by block chunk id) win when they hold an entry."""
    by_label = {p.label: p for p in passages}
    out: list[Citation] = []
    for ch in checks:
        if ch.code is not None or ch.n not in renumber or ch.page is None:
            continue
        p = by_label[ch.source]
        page_boxes, precision = _boxes_for(boxes.get(ch.n), ch)
        first_leaf = p.leaf_ids[0] if p.leaf_ids else p.chunk_id
        score = p.score
        raw_score = (scores or {}).get(first_leaf)
        if raw_score is not None and top_score:
            score = max(0.0, min(1.0, raw_score / top_score))
        section = (sections or {}).get(p.chunk_id, p.anchor_section)
        printed = p.printed_page if ch.page == p.page_start else None
        out.append(
            Citation(
                n=renumber[ch.n],
                document_id=p.document_id,
                file=p.file,
                title=p.title,
                anchor=p.anchor_label or f"S. {printed or ch.page}",
                page=ch.page,
                page_end=ch.page_end or ch.page,
                printed_page=printed,
                section=section,
                quote=_quote(p.text, p.char_start, ch),
                verified=True,
                chunk_id=p.chunk_id,
                boxes=page_boxes,
                box_precision=precision,
                score=score,
            )
        )
    return sorted(out, key=lambda c: c.n)


def _boxes_for(value: Any, ch: CitationCheck) -> tuple[list[QuoteBox], BoxPrecision]:
    """Boxes in page order + precision; a `(per page, precision)` tuple is flattened too. None -> ([], page)."""
    if isinstance(value, tuple):
        per_page, precision = value
        return [b for page in sorted(per_page) for b in per_page[page]], precision
    if value:
        return list(value), ch.box_precision or "word"
    return [], "page"


def _quote(text: str, char_start: int, ch: CitationCheck) -> str:
    """The verified quote as it stands in the document (the slice the offsets name), whitespace runs (line and
    page breaks) shown as one space."""
    assert ch.char_start is not None and ch.char_end is not None
    return " ".join(text[ch.char_start - char_start : ch.char_end - char_start].split())


def history_answer(answer: str, cites: Sequence[Citation]) -> str:
    """The answer as re-sent in later turns: text + one line per citation "[n] <anchor>, <title>" (labels only,
    never the quote or passage)."""
    lines = [f"[{c.n}] {c.anchor}, {c.title or c.file}" for c in sorted(cites, key=lambda c: c.n)]
    return "\n".join([answer.rstrip(), *lines]) if lines else answer.rstrip()
