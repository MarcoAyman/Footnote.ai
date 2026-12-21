"""Text lane (I2, decision P5): born-digital pages read with pypdfium2, one Element per row segment. Owner: P2-A.

Reading order is top to bottom, then left to right inside a row (the lane only gets single-column pages; columns
and tables go to the layout lane). Every element carries word boxes (runs of non-space chars) so quote boxes can be
derived later (P12). Kinds: HEADING (bold or larger than the page's body size), MARGIN (a bare number outside the
body column: Rn./Rz.), TEXT otherwise. Running headers and footers stay TEXT here: normalise reads the printed page
from them and removes them.
"""

from __future__ import annotations

import re

import pypdfium2 as pdfium

from footnote.ingest.lanes.pdfium_pages import PageGlyphs, Row, Segment, page_glyphs, rows
from footnote.ingest.model import Element, ElementKind, Lane, WordBox

HEADING_SIZE_RATIO = 1.15  # a segment this much larger than the body size is a heading
MARGIN_NUMBER = re.compile(r"^\d{1,4}$")
MARGIN_TOL = 2.0  # points outside the body column


def _box(glyphs) -> tuple[float, float, float, float]:
    ink = [g for g in glyphs if not g.space] or glyphs
    return (
        round(min(g.x0 for g in ink), 2),
        round(min(g.y0 for g in ink), 2),
        round(max(g.x1 for g in ink), 2),
        round(max(g.y1 for g in ink), 2),
    )


def _words(seg: Segment) -> list[WordBox]:
    words: list[WordBox] = []
    cur: list[tuple[int, int, int]] = []
    for span in seg.spans:
        if cur and span[0] != cur[-1][1]:
            words.append(_word(seg, cur))
            cur = []
        cur.append(span)
    if cur:
        words.append(_word(seg, cur))
    return words


def _word(seg: Segment, spans: list[tuple[int, int, int]]) -> WordBox:
    return WordBox(start=spans[0][0], end=spans[-1][1], box=_box([seg.glyphs[i] for _, _, i in spans]))


def _dominant(values: list) -> object:
    counts: dict = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return max(sorted(counts), key=lambda v: counts[v])


def _body_column(page_rows: list[Row]) -> tuple[float, float, float]:
    """(body x0, body x1, body size): the most common left edge and size, the 95th percentile right edge."""
    segs = [s for r in page_rows for s in r.segments]
    if not segs:
        return 0.0, 0.0, 0.0
    weights = [(round(s.x0), len(s.text)) for s in segs]
    left_counts: dict[int, int] = {}
    for x, w in weights:
        left_counts[x] = left_counts.get(x, 0) + w
    body_x0 = float(max(sorted(left_counts), key=lambda x: left_counts[x]))
    rights = sorted(s.x1 for s in segs)
    body_x1 = rights[min(len(rights) - 1, int(0.95 * len(rights)))]
    sizes = [r.size for r in page_rows for s in r.segments for _ in range(len(s.text))]
    return body_x0, body_x1, float(_dominant(sizes))


def page_elements(pg: PageGlyphs) -> list[Element]:
    """Elements of one page in reading order (order 0..n-1)."""
    page_rows = rows(pg)
    body_x0, body_x1, body_size = _body_column(page_rows)
    out: list[Element] = []
    for row in page_rows:
        for seg in row.segments:
            ink = [g for g in seg.glyphs if not g.space]
            font_ids = [g.font for g in ink]
            font_id = int(_dominant(font_ids))
            name, _ = pg.fonts[font_id] if font_id < len(pg.fonts) else ("", False)
            bold_share = sum(pg.fonts[g.font][1] for g in ink) / len(ink)
            size = float(_dominant([g.size for g in ink]))
            bbox = _box(seg.glyphs)
            text = seg.text
            if MARGIN_NUMBER.match(text) and (
                bbox[2] < body_x0 - MARGIN_TOL or (bbox[0] > body_x1 + MARGIN_TOL and body_x1 > body_x0)
            ):
                kind = ElementKind.MARGIN
            elif bold_share >= 0.6 or (body_size and size >= HEADING_SIZE_RATIO * body_size):
                kind = ElementKind.HEADING
            else:
                kind = ElementKind.TEXT
            out.append(
                Element(
                    page=pg.page,
                    order=len(out),
                    kind=kind,
                    text=text,
                    bbox=bbox,
                    lane=Lane.TEXT,
                    font=name or None,
                    size=round(size, 2),
                    bold=bold_share >= 0.6,
                    words=_words(seg),
                )
            )
    return out


def read_pages(pdf: pdfium.PdfDocument, pages: list[int]) -> dict[int, list[Element]]:
    """Text-lane elements for the given 1-based pages."""
    return {p: page_elements(page_glyphs(pdf, p)) for p in pages}
