"""Rendered answer + API citations (P4-B). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from footnote.retrieve.model import Citation, CitationCheck, Lang, Passage, SentenceCheck


def render_answer(
    sentences: Sequence[SentenceCheck],
    checks: Sequence[CitationCheck],
    *,
    language: Lang,
    prompts: dict[str, Any],
) -> tuple[str, list[str], dict[int, int]]:
    """Backed sentences joined, each followed by its surviving cites renumbered 1..m in first-use order as "[n]";
    -> (answer text, unbacked sentences, old n -> new n). Refused turns use `refusal_text[reason][language]`."""
    raise NotImplementedError("P4-B")


def citations(
    checks: Sequence[CitationCheck],
    renumber: dict[int, int],
    passages: Sequence[Passage],
    *,
    boxes: dict[int, Any],
    top_score: float | None,
) -> list[Citation]:
    """API Citation per surviving check (verified = True), ordered by new n."""
    raise NotImplementedError("P4-B")


def history_answer(answer: str, cites: Sequence[Citation]) -> str:
    """The answer as re-sent in later turns: text + one line per citation "[n] <anchor>, <title>" (labels only,
    never the quote or passage)."""
    raise NotImplementedError("P4-B")
