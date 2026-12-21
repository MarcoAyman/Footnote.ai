"""Q8 verify: prove every quote (P4-B). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from footnote.retrieve.model import BoxPrecision, CitationCheck, ModelAnswer, Passage, QuoteBox, SentenceCheck


def normalise(text: str) -> tuple[str, list[int]]:
    """Comparison form + map back to original offsets: drop superscript digits (P2 P10) and soft hyphens, map
    typographic quotes/dashes/nbsp to ASCII, collapse every whitespace run (incl. \\n, \\f) to one space, NFC.
    Case-sensitive. `map[i]` = offset in `text` of normalised char i."""
    raise NotImplementedError("P4-B")


def page_starts(conn: Any, document_id: uuid.UUID, *, keys: Any) -> list[int]:
    """Document offset of each page start (doc text = page texts joined by "\\f"); cached per document id in RAM
    (offsets only, no text kept)."""
    raise NotImplementedError("P4-B")


def quote_boxes(
    conn: Any, document_id: uuid.UUID, char_start: int, char_end: int, *, keys: Any
) -> tuple[dict[int, list[QuoteBox]], BoxPrecision]:
    """Boxes per page from pages.boxes_enc word boxes overlapping the quote (page-local offsets), merged per line,
    as page-size fractions. No word boxes -> line/block union if available, else the whole page (`page`)."""
    raise NotImplementedError("P4-B")


def verify(
    answer: ModelAnswer,
    passages: Sequence[Passage],
    *,
    min_quote_words: int,
    leaf_texts: dict[str, str],
) -> tuple[list[CitationCheck], list[SentenceCheck]]:
    """Per citation: source label exists; normalised quote is a substring of the normalised passage text (first
    occurrence); words >= min_quote_words or quote == the whole text of a leaf in the block (`leaf_texts` by chunk
    id); doc offsets = passage.char_start + mapped offset; page from page_starts. Cut citations get `code`. A sentence
    is backed when at least one of its cites survives. Boxes are filled by the caller via quote_boxes."""
    raise NotImplementedError("P4-B")
