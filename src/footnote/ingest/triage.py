"""I1 triage: per page chars, printable, word-likeness, image cover, columns, table guess, rotation, lane. Owner: P2-A.

Lane rules (ingest.triage_* thresholds, plan 5.1, brief 3.2), first match wins:

- skip   : chars <= triage_skip_max_chars and no image (blank page; listed, never hidden)
- ocr    : chars < triage_text_min_chars with image_cover >= triage_ocr_min_image_cover, or printable <
           triage_min_printable, or wordlike < triage_min_wordlike (a broken text layer)
- layout : columns >= 2 or table_guess
- text   : otherwise

`image_cover` is the share of the page covered by image objects. A page without usable text whose content is drawn
as vector paths (outlined glyphs: B15) counts the extent of those paths too, so it reaches the OCR lane instead of
being skipped as blank. `wordlike` is measured only when a page has at least WORDLIKE_MIN_TOKENS tokens (1.0
otherwise), so a sparse page is never sent to OCR on a handful of tokens.
"""

from __future__ import annotations

import re
import unicodedata

import numpy as np
import pypdfium2 as pdfium
import pypdfium2.raw as R

from footnote.ingest.lanes.pdfium_pages import PageGlyphs, Row, page_box, page_glyphs, rows
from footnote.ingest.model import (
    DocContext,
    IngestError,
    IngestFailure,
    Lane,
    PageTriage,
    TriageDetail,
    TriageResult,
)
from footnote.runs.stage import StageTimer
from footnote.settings import IngestSettings

STAGE_VERSION = 2  # bump when the output for the same input changes (resume fingerprint)

WORDLIKE_MIN_TOKENS = 10
NO_IMAGE_COVER = 0.01  # below this share the page has no image
VECTOR_MIN_PATHS = 200  # a text-less page drawn with at least this many paths holds vector text
GRID = 64  # image-cover raster (GRID x GRID cells)
GUTTER_BIN = 2.0  # points per column-histogram bin
GUTTER_MIN_PT = 6.0  # narrowest gutter between two columns
GUTTER_MAX_SHARE = 0.1  # rows allowed to cross a gutter (full-width headings)
COLUMN_MIN_SHARE = 0.25  # rows on each side of a gutter
COLUMN_MIN_ROWS = 8
TABLE_MIN_SEGMENTS = 3
TABLE_MIN_ROWS = 5
TABLE_MIN_SHARE = 0.3
_STRIP = ".,;:!?()[]{}\"'„“”‚‘’«»-–—‒/*§%€$&+=<>|…·•¹²³⁴⁵⁶⁷⁸⁹⁰"
_WORD = re.compile(r"^[^\W\d_]+(?:[-.'’][^\W\d_]+)*\.?$")
_NUMBER = re.compile(r"^\d+(?:[.,:/-]\d+)*[^\W\d_]{0,2}$")
_BAD_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cs", "Cn"})


def _printable(pg: PageGlyphs) -> tuple[int, float]:
    ink = [g.ch for g in pg.glyphs if not g.space]
    if not ink:
        return 0, 1.0
    bad = sum(1 for c in ink if c == "�" or unicodedata.category(c) in _BAD_CATEGORIES and c != "\xad")
    bad = min(len(ink), bad + pg.unmapped)
    return len(ink), round(1 - bad / len(ink), 4)


def _wordlike(page_rows: list[Row]) -> float:
    tokens = [t.strip(_STRIP) for r in page_rows for s in r.segments for t in s.text.split()]
    tokens = [t for t in tokens if t]
    if len(tokens) < WORDLIKE_MIN_TOKENS:
        return 1.0
    good = sum(1 for t in tokens if _WORD.match(t) or _NUMBER.match(t))
    return round(good / len(tokens), 4)


def _image_cover(page: pdfium.PdfPage, chars: int, text_min: int) -> float:
    left, bottom, right, top = page_box(page)
    w, h = max(right - left, 1.0), max(top - bottom, 1.0)
    grid = np.zeros((GRID, GRID), dtype=bool)
    paths: list[tuple[float, float, float, float]] = []
    for obj in page.get_objects(max_depth=5):
        if obj.type == R.FPDF_PAGEOBJ_IMAGE:
            x0, y0, x1, y1 = obj.get_bounds()
            c0 = int(np.clip((x0 - left) / w * GRID, 0, GRID))
            c1 = int(np.clip(np.ceil((x1 - left) / w * GRID), 0, GRID))
            r0 = int(np.clip((y0 - bottom) / h * GRID, 0, GRID))
            r1 = int(np.clip(np.ceil((y1 - bottom) / h * GRID), 0, GRID))
            grid[r0:r1, c0:c1] = True
        elif obj.type == R.FPDF_PAGEOBJ_PATH and chars < text_min:
            paths.append(obj.get_bounds())
    cover = float(grid.mean())
    if len(paths) >= VECTOR_MIN_PATHS:
        x0 = max(min(p[0] for p in paths), left)
        y0 = max(min(p[1] for p in paths), bottom)
        x1 = min(max(p[2] for p in paths), right)
        y1 = min(max(p[3] for p in paths), top)
        cover = max(cover, max(0.0, x1 - x0) * max(0.0, y1 - y0) / (w * h))
    return round(min(cover, 1.0), 4)


def _columns(page_rows: list[Row], width: float) -> int:
    """1 + the number of gutters: empty vertical strips with enough rows on both sides.

    Coverage is per glyph (ink), not per segment: two columns whose gutter is narrower than the segment gap merge
    into one segment per row, and the segment's extent would hide the gutter (the text lane then interleaves them).
    """
    n = len(page_rows)
    if n < COLUMN_MIN_ROWS or width <= 0:
        return 1
    bins = int(np.ceil(width / GUTTER_BIN)) + 1
    cov = np.zeros(bins, dtype=np.int32)
    for r in page_rows:
        hit = np.zeros(bins, dtype=bool)
        for s in r.segments:
            for g in s.glyphs:
                if not g.space:
                    hit[int(max(g.x0, 0) // GUTTER_BIN) : int(min(g.x1, width) // GUTTER_BIN) + 1] = True
        cov += hit
    lo, hi = int(0.15 * width / GUTTER_BIN), int(0.85 * width / GUTTER_BIN)
    empty = cov <= GUTTER_MAX_SHARE * n
    gutters, b = 0, lo
    min_bins = int(np.ceil(GUTTER_MIN_PT / GUTTER_BIN))
    while b < hi:
        if not empty[b]:
            b += 1
            continue
        e = b
        while e < hi and empty[e]:
            e += 1
        if e - b >= min_bins:
            left_ok = cov[:b].max(initial=0) >= COLUMN_MIN_SHARE * n
            right_ok = cov[e:].max(initial=0) >= COLUMN_MIN_SHARE * n
            gutters += int(left_ok and right_ok)
        b = e
    return 1 + gutters


def _table_guess(page_rows: list[Row]) -> bool:
    multi = sum(1 for r in page_rows if len(r.segments) >= TABLE_MIN_SEGMENTS)
    return multi >= TABLE_MIN_ROWS and multi >= TABLE_MIN_SHARE * len(page_rows)


def lane_for(t: PageTriage, cfg: IngestSettings) -> Lane:
    """The lane rule (pure; unit-tested on synthetic values)."""
    if t.chars <= cfg.triage_skip_max_chars and t.image_cover < NO_IMAGE_COVER:
        return Lane.SKIP
    if (
        (t.chars < cfg.triage_text_min_chars and t.image_cover >= cfg.triage_ocr_min_image_cover)
        or t.printable < cfg.triage_min_printable
        or t.wordlike < cfg.triage_min_wordlike
    ):
        return Lane.OCR
    if t.columns >= 2 or t.table_guess:
        return Lane.LAYOUT
    return Lane.TEXT


def page_triage(pdf: pdfium.PdfDocument, page_no: int, cfg: IngestSettings) -> PageTriage:
    pg = page_glyphs(pdf, page_no)
    page_rows = rows(pg)
    chars, printable = _printable(pg)
    page = pdf[page_no - 1]
    try:
        cover = _image_cover(page, chars, cfg.triage_text_min_chars)
    finally:
        page.close()
    t = PageTriage(
        page=page_no,
        width=pg.width,
        height=pg.height,
        rotation=pg.rotation,
        chars=chars,
        printable=printable,
        wordlike=_wordlike(page_rows),
        image_cover=cover,
        columns=_columns(page_rows, pg.width),
        table_guess=_table_guess(page_rows),
        lane=Lane.TEXT,
    )
    return t.model_copy(update={"lane": lane_for(t, cfg)})


def open_pdf(data: bytes) -> pdfium.PdfDocument:
    """pypdfium2 document from bytes; password -> pdf_encrypted, unreadable -> pdf_broken."""
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        if getattr(exc, "err_code", None) == R.FPDF_ERR_PASSWORD:
            raise IngestFailure(IngestError.PDF_ENCRYPTED) from None
        raise IngestFailure(IngestError.PDF_BROKEN) from None
    except Exception:  # noqa: BLE001 - any parser error is a broken PDF; never the message
        raise IngestFailure(IngestError.PDF_BROKEN) from None


def triage(ctx: DocContext, rec: StageTimer) -> TriageResult:
    """Read `ctx.pdf` with pypdfium2. Raise IngestFailure(pdf_encrypted|pdf_broken|too_many_pages).
    Fill rec.output (pages, lane counts) and rec.detail = TriageDetail(...).model_dump(mode="json")."""
    cfg = ctx.settings.ingest
    pdf = open_pdf(ctx.pdf)
    try:
        n = len(pdf)
        rec.input = {"bytes": len(ctx.pdf), "pages": n}
        if n == 0:
            raise IngestFailure(IngestError.PDF_BROKEN)
        if n > cfg.max_pages:
            raise IngestFailure(IngestError.TOO_MANY_PAGES)
        pages: list[PageTriage] = []
        for p in range(1, n + 1):
            try:
                pages.append(page_triage(pdf, p, cfg))
            except IngestFailure:
                raise
            except Exception:  # noqa: BLE001 - one unreadable page breaks the document; never the message
                raise IngestFailure(IngestError.PDF_BROKEN) from None
            if p % 50 == 0:
                ctx.check_deadline()
    finally:
        pdf.close()
    lanes = {lane.value: 0 for lane in Lane}
    for t in pages:
        lanes[t.lane.value] += 1
    lanes = {k: v for k, v in lanes.items() if v}
    rec.output = {"pages": len(pages), "lanes": lanes, "chars": sum(t.chars for t in pages)}
    rec.detail = TriageDetail(lanes=lanes, pages=pages).model_dump(mode="json")
    return TriageResult(pages=pages, lanes=lanes)
