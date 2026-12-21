"""Q8 verify: prove every quote (P4-B).

A quote survives when, after `normalise` on both sides, it is a substring of the passage it names and it has at
least `min_quote_words` words (or it is the whole text of a leaf of that block). Its document offsets come back
through the normalisation map, its pages from the "\\f" page separators inside the passage text (document text =
page texts joined by "\\f", P2 decision P1), and its highlight boxes from the word boxes in `pages.boxes_enc`.
"""

from __future__ import annotations

import threading
import unicodedata
import uuid
from collections.abc import Sequence
from typing import Any

from footnote.retrieve.model import (
    BoxPrecision,
    CitationCheck,
    ModelAnswer,
    Passage,
    QueryCode,
    QuoteBox,
    SentenceCheck,
)

# --- normalisation -------------------------------------------------------------------------------

_DROP = frozenset(
    "⁰¹²³⁴⁵⁶⁷⁸⁹"  # superscript Satz numbers glued to the sentence start (P2 decision P10)
    "\u00ad"  # soft hyphen
    "\u200b\u200c\u200d\u2060\ufeff"  # zero-width characters
)
_SHY = "\u00ad"
_MAP = {
    **dict.fromkeys("\u201e\u201c\u201d\u201f\u00ab\u00bb\u2033", '"'),  # „ “ ” ‟ « » ″
    **dict.fromkeys("\u201a\u2018\u2019\u201b\u2039\u203a\u2032", "'"),  # ‚ ‘ ’ ‛ ‹ › ′
    **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"),  # hyphens, dashes, minus
}


def _normalise(text: str) -> tuple[str, list[int], list[int]]:
    """Comparison form + per char the [start, end) offsets in `text` of the source it came from.

    One pass: drop, map, collapse whitespace runs (a space is only written before the next kept character, so the
    result has no leading or trailing space); whitespace right after a soft hyphen is dropped with it (a hyphen
    left at a line end). Then NFC per base character + its combining marks."""
    out: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    space_at: int | None = None  # start of a pending whitespace run
    space_end = 0
    after_shy = False
    for i, ch in enumerate(text):
        if ch in _DROP:
            after_shy = after_shy or ch == _SHY
            continue
        ch = _MAP.get(ch, ch)
        if ch.isspace():
            if not after_shy:
                if space_at is None:
                    space_at = i
                space_end = i + 1
            continue
        after_shy = False
        if space_at is not None:
            if out:
                out.append(" ")
                starts.append(space_at)
                ends.append(space_end)
            space_at = None
        out.append(ch)
        starts.append(i)
        ends.append(i + 1)
    norm = "".join(out)
    if unicodedata.is_normalized("NFC", norm):
        return norm, starts, ends
    return _nfc(out, starts, ends)


def _nfc(chars: list[str], starts: list[int], ends: list[int]) -> tuple[str, list[int], list[int]]:
    """NFC per cluster (base + combining marks); every composed char maps to the whole cluster's source span."""
    out: list[str] = []
    s_out: list[int] = []
    e_out: list[int] = []
    i = 0
    while i < len(chars):
        j = i + 1
        while j < len(chars) and unicodedata.combining(chars[j]):
            j += 1
        composed = unicodedata.normalize("NFC", "".join(chars[i:j]))
        for c in composed:
            out.append(c)
            s_out.append(starts[i])
            e_out.append(ends[j - 1])
        i = j
    return "".join(out), s_out, e_out


def normalise(text: str) -> tuple[str, list[int]]:
    """Comparison form + map back to original offsets: drop superscript digits (P2 P10) and soft hyphens, map
    typographic quotes/dashes/nbsp to ASCII, collapse every whitespace run (incl. \\n, \\f) to one space, NFC.
    Case-sensitive. `map[i]` = offset in `text` of normalised char i."""
    norm, starts, _ends = _normalise(text)
    return norm, starts


# --- pages and boxes -----------------------------------------------------------------------------

_VISIBLE = (
    "(d.session_id IS NULL OR EXISTS "
    "(SELECT 1 FROM sessions s WHERE s.id = d.session_id AND s.status <> 'deleting'))"
)
_PAGE_CACHE: dict[tuple[uuid.UUID, Any], list[int]] = {}
_PAGE_CACHE_MAX = 512
_PAGE_LOCK = threading.Lock()


def clear_page_cache() -> None:
    with _PAGE_LOCK:
        _PAGE_CACHE.clear()


def page_starts(conn: Any, document_id: uuid.UUID, *, keys: Any) -> list[int]:
    """Document offset of each page start (doc text = page texts joined by "\\f"); cached per document id in RAM
    (offsets only, no text kept). The cache key includes the document row's `created_at`, so a re-ingest (delete +
    insert under the same id) never serves stale offsets. Unknown or hidden document -> []."""
    from footnote.db.repos._codec import unseal

    row = conn.execute(
        f"SELECT d.key_id, d.created_at FROM documents d WHERE d.id = %s AND {_VISIBLE}", (document_id,)
    ).fetchone()
    if row is None:
        return []
    key_id, created = row
    with _PAGE_LOCK:
        hit = _PAGE_CACHE.get((document_id, created))
    if hit is not None:
        return list(hit)
    dek = keys.dek(key_id)
    starts: list[int] = []
    pos = 0
    for page, blob in conn.execute(
        "SELECT page, text_enc FROM pages WHERE document_id = %s ORDER BY page", (document_id,)
    ):
        text = unseal(dek, "pages", "text_enc", (document_id, page), blob) or ""
        starts.append(pos)
        pos += len(text) + 1  # the "\f" between pages
    with _PAGE_LOCK:
        if len(_PAGE_CACHE) >= _PAGE_CACHE_MAX:
            _PAGE_CACHE.pop(next(iter(_PAGE_CACHE)))
        _PAGE_CACHE[(document_id, created)] = list(starts)
    return starts


def page_of(starts: Sequence[int], offset: int) -> int:
    """1-based page holding a document offset (a separator belongs to the page before it)."""
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1


def _clamp(v: float) -> float:
    return min(1.0, max(0.0, v))


def _fraction(
    x0: float, y0: float, x1: float, y1: float, width: float, height: float, page: int | None = None
) -> QuoteBox:
    x, y = _clamp(x0 / width), _clamp(y0 / height)
    return QuoteBox(
        x=x,
        y=y,
        w=min(_clamp((x1 - x0) / width), 1.0 - x),
        h=min(_clamp((y1 - y0) / height), 1.0 - y),
        page=page,
    )


def merge_lines(words: Sequence[Sequence[float]]) -> list[tuple[float, float, float, float]]:
    """Word boxes (x0, y0, x1, y1) in reading order -> one box per line: a word joins the current line when it
    overlaps it vertically by at least half the smaller height and starts right of the previous word's start (a
    jump back to the left is a new line, e.g. the next column)."""
    lines: list[list[float]] = []
    prev_x0 = 0.0
    for x0, y0, x1, y1 in words:
        last_x0, prev_x0 = prev_x0, x0
        if lines:
            cur = lines[-1]
            overlap = min(cur[3], y1) - max(cur[1], y0)
            smaller = max(min(cur[3] - cur[1], y1 - y0), 1e-6)
            if overlap >= 0.5 * smaller and x0 >= last_x0:
                cur[0], cur[1], cur[2], cur[3] = (
                    min(cur[0], x0),
                    min(cur[1], y0),
                    max(cur[2], x1),
                    max(cur[3], y1),
                )
                continue
        lines.append([x0, y0, x1, y1])
    return [(a, b, c, d) for a, b, c, d in lines]


def quote_boxes(
    conn: Any, document_id: uuid.UUID, char_start: int, char_end: int, *, keys: Any
) -> tuple[dict[int, list[QuoteBox]], BoxPrecision]:
    """Boxes per page from pages.boxes_enc word boxes overlapping the quote (page-local offsets), merged per line,
    as page-size fractions. No word boxes -> line/block union if available, else the whole page (`page`).

    Only word boxes are persisted (P2 decision P12), so the fallback is the whole page. The precision returned is
    the coarsest over the quote's pages."""
    from footnote.db.repos import documents as doc_repo

    starts = page_starts(conn, document_id, keys=keys)
    if not starts or char_end <= char_start:
        return {}, "page"
    first, last = page_of(starts, char_start), page_of(starts, char_end - 1)
    out: dict[int, list[QuoteBox]] = {}
    precision: BoxPrecision = "word"
    for page in range(first, last + 1):
        row = doc_repo.get_page(conn, document_id, page, keys=keys)
        lo = max(char_start - starts[page - 1], 0)
        hi = char_end - starts[page - 1]
        words = [b[2:] for b in (row.boxes or []) if b[0] < hi and b[1] > lo] if row is not None else []
        if row is None or not words or not row.width or not row.height:
            out[page] = [QuoteBox(x=0.0, y=0.0, w=1.0, h=1.0, page=page)]
            precision = "page"
            continue
        out[page] = [_fraction(*line, row.width, row.height, page) for line in merge_lines(words)]
    return out, precision


# --- verify --------------------------------------------------------------------------------------


def _locate(quote: str, passage: str) -> tuple[str, int] | None:
    """(normalised quote, index in the normalised passage) or None. A quote wrapped in one pair of quotation
    marks is also tried without them (the model sometimes quotes the quote)."""
    if not quote:
        return None
    idx = passage.find(quote)
    if idx >= 0:
        return quote, idx
    if len(quote) > 2 and quote[0] == quote[-1] and quote[0] in "\"'":
        inner = quote[1:-1].strip()
        idx = passage.find(inner) if inner else -1
        if idx >= 0:
            return inner, idx
    return None


def _doc_prefix(chunk_id: str) -> str:
    return chunk_id.split(":", 1)[0]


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
    is backed when at least one of its cites survives. Boxes are filled by the caller via quote_boxes.

    `leaf_texts`: chunk id -> leaf text for the leaves of the selected blocks; a leaf counts for a passage when it
    belongs to the passage's document (the quote was already found inside the block). A leaf-level block counts
    as its own leaf. Pages come from the "\\f" separators inside the passage text, which equals the document slice
    `[char_start, char_end)`, so no page lookup is needed here (`page_starts` serves `quote_boxes`)."""
    by_label = {p.label: p for p in passages}
    norm_cache: dict[str, tuple[str, list[int], list[int]]] = {}
    checks: list[CitationCheck] = []
    for c in answer.citations:
        quote = _normalise(c.quote)[0]
        words = len(quote.split())
        p = by_label.get(c.source)
        if p is None:
            checks.append(
                CitationCheck(
                    n=c.n,
                    source=c.source,
                    chunk_id=None,
                    found=False,
                    verbatim=False,
                    words=words,
                    whole_leaf=False,
                    code=QueryCode.SOURCE_MISSING,
                )
            )
            continue
        if p.label not in norm_cache:
            norm_cache[p.label] = _normalise(p.text)
        ptext, pstarts, pends = norm_cache[p.label]
        located = _locate(quote, ptext)
        if located is None:
            checks.append(
                CitationCheck(
                    n=c.n,
                    source=c.source,
                    chunk_id=p.chunk_id,
                    found=True,
                    verbatim=False,
                    words=words,
                    whole_leaf=False,
                    code=QueryCode.NOT_VERBATIM,
                )
            )
            continue
        quote, idx = located
        words = len(quote.split())
        prefix = _doc_prefix(p.chunk_id)
        whole_leaf = (p.level == "leaf" and quote == ptext) or any(
            _doc_prefix(cid) == prefix and _normalise(text)[0] == quote for cid, text in leaf_texts.items()
        )
        local_start, local_end = pstarts[idx], pends[idx + len(quote) - 1]
        checks.append(
            CitationCheck(
                n=c.n,
                source=c.source,
                chunk_id=p.chunk_id,
                found=True,
                verbatim=True,
                words=words,
                whole_leaf=whole_leaf,
                page=p.page_start + p.text.count("\f", 0, local_start),
                page_end=p.page_start + p.text.count("\f", 0, local_end - 1),
                char_start=p.char_start + local_start,
                char_end=p.char_start + local_end,
                code=None if (words >= min_quote_words or whole_leaf) else QueryCode.TOO_SHORT,
            )
        )
    surviving = {ch.n for ch in checks if ch.code is None}
    sentences = [
        SentenceCheck(text=s.text, cites=list(s.cites), backed=any(n in surviving for n in s.cites))
        for s in answer.sentences
    ]
    return checks, sentences


def attach_boxes(
    conn: Any, checks: Sequence[CitationCheck], passages: Sequence[Passage], *, keys: Any
) -> tuple[list[CitationCheck], dict[int, list[QuoteBox]]]:
    """Boxes for every surviving check -> (checks with `boxes` count + `box_precision`, boxes by check n). The
    boxes cover every page the quote crosses, page order, each with its `page`; the second value is what
    `render.citations(boxes=...)` takes."""
    docs = {p.label: p.document_id for p in passages}
    out: list[CitationCheck] = []
    boxes: dict[int, list[QuoteBox]] = {}
    for ch in checks:
        if ch.code is not None or ch.char_start is None or ch.char_end is None:
            out.append(ch)
            continue
        per_page, precision = quote_boxes(conn, docs[ch.source], ch.char_start, ch.char_end, keys=keys)
        boxes[ch.n] = [b for page in sorted(per_page) for b in per_page[page]]
        out.append(ch.model_copy(update={"box_precision": precision, "boxes": len(boxes[ch.n])}))
    return out, boxes
