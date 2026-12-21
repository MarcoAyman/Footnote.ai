"""I2 convert: positioned elements per lane (text: pypdfium2; layout + OCR: Docling on CPU). Owner: P2-A.

Fallback chain per page (brief 3.2): text -> layout -> ocr; layout -> ocr; an OCR error leaves the page empty
(listed). Without the `ingest` extra (Docling not installed, e.g. CI) layout pages are read by the text lane and OCR
pages stay empty; both are noted. Notes carry one `lane_fallback:<page>` / `empty_page:<page>` per page, so
`documents.warnings` counts pages. The document fails with `convert_failed` only when no page produced text and at
least one lane raised, with `empty_document` when no page produced text and nothing raised.

Determinism: the artefact holds no timings (`ConvertResult.lane_seconds` stays empty); seconds per lane go to the
stage detail and `rec.output` only.
"""

from __future__ import annotations

import re
import time
from typing import Any

from footnote.ingest.lanes import text_lane
from footnote.ingest.lanes.pdfium_pages import page_glyphs
from footnote.ingest.model import (
    ConvertDetail,
    ConvertResult,
    DocContext,
    Element,
    IngestError,
    IngestFailure,
    IngestWarning,
    Lane,
    PageGeom,
    TriageResult,
)
from footnote.ingest.triage import open_pdf
from footnote.runs.stage import StageTimer
from footnote.types import StageStatus

STAGE_VERSION = 7  # bump when the output for the same input changes (resume fingerprint)
DEADLINE_EVERY = 25  # text-lane pages between deadline checks
_SURROGATE = re.compile("[\ud800-\udfff]")  # pdfium hands out UTF-16 halves of astral glyphs one by one
DOCLING_RANGE_MAX = 16  # pages per Docling call: bounds memory and the time between deadline checks


def _docling(settings):
    """The Docling lane module, or None when the `ingest` extra or the pinned models are missing."""
    try:
        from footnote.ingest.lanes import docling_lane
    except ImportError:
        return None
    return docling_lane if docling_lane.available(settings) else None


def _ranges(pages: list[int], max_len: int = DOCLING_RANGE_MAX) -> list[tuple[int, int]]:
    """Contiguous [start, end] page ranges (1-based, inclusive), at most max_len pages each."""
    out: list[tuple[int, int]] = []
    for p in sorted(pages):
        if out and p == out[-1][1] + 1 and p - out[-1][0] < max_len:
            out[-1] = (out[-1][0], p)
        else:
            out.append((p, p))
    return out


class _State:
    def __init__(self) -> None:
        self.elements: dict[int, list[Element]] = {}
        self.final: dict[int, Lane] = {}
        self.fallbacks: list[dict[str, Any]] = []
        self.errors: set[int] = set()
        self.seconds: dict[str, float] = {}
        self.docling: dict[str, str] = {}

    def fallback(self, page: int, src: Lane, dst: Lane | None, code: str) -> None:
        self.fallbacks.append(
            {"page": page, "from": src.value, "to": dst.value if dst else "none", "code": code}
        )


def _text_lane(ctx: DocContext, pdf, pages: list[int], st: _State, origin: Lane) -> list[int]:
    """Read pages with the text lane; returns pages that failed (for the next lane)."""
    failed: list[int] = []
    for i, p in enumerate(pages):
        if i and i % DEADLINE_EVERY == 0:
            ctx.check_deadline()
        try:
            st.elements[p] = text_lane.page_elements(page_glyphs(pdf, p))
            st.final[p] = Lane.TEXT
            st.errors.discard(p)
        except Exception as exc:  # noqa: BLE001 - the next lane reads the page; never the message
            st.errors.add(p)
            failed.append(p)
            if origin is Lane.TEXT:
                st.fallback(p, Lane.TEXT, Lane.LAYOUT, f"exception:{type(exc).__name__}")
    return failed


def _docling_lane(ctx: DocContext, dl, pages: list[int], st: _State, lane: Lane) -> list[int]:
    """Read contiguous ranges with Docling (layout or OCR); returns pages whose range failed."""
    failed: list[int] = []
    for start, end in _ranges(pages):
        ctx.check_deadline()
        try:
            out = dl.convert_range(ctx, start, end, ocr=lane is Lane.OCR)
        except IngestFailure:
            raise
        except Exception as exc:  # noqa: BLE001 - the next lane reads these pages; never the message
            for p in range(start, end + 1):
                st.errors.add(p)
                failed.append(p)
                st.fallback(
                    p, lane, Lane.OCR if lane is Lane.LAYOUT else None, f"exception:{type(exc).__name__}"
                )
            continue
        for p in range(start, end + 1):
            st.elements[p] = out.get(p, [])
            st.final[p] = lane
            st.errors.discard(p)
    st.docling = dl.versions(ctx.settings)
    return failed


def _clean(el: Element) -> Element:
    """Lone surrogates -> U+FFFD (one char for one: word offsets stay valid); they cannot be encoded as UTF-8."""
    text = _SURROGATE.sub("\ufffd", el.text)
    font = _SURROGATE.sub("\ufffd", el.font) if el.font else el.font
    if text == el.text and font == el.font:
        return el
    return el.model_copy(update={"text": text, "font": font})


def convert(ctx: DocContext, rec: StageTimer, triage: TriageResult) -> ConvertResult:
    """A lane error falls to the next lane (note lane_fallback); an empty page is listed (empty_page). Docling runs
    with TMPDIR=ctx.workdir and models from ingest.docling_artifacts_dir; call ctx.check_deadline() between pages."""
    lanes = {t.page: t.lane for t in triage.pages}
    st = _State()
    dl = _docling(ctx.settings)
    pdf = open_pdf(ctx.pdf)
    try:
        for p, lane in lanes.items():
            if lane is Lane.SKIP:
                st.elements[p], st.final[p] = [], Lane.SKIP
        t0 = time.perf_counter()
        to_layout = _text_lane(ctx, pdf, [p for p, ln in lanes.items() if ln is Lane.TEXT], st, Lane.TEXT)
        st.seconds["text"] = time.perf_counter() - t0
        layout = sorted([p for p, ln in lanes.items() if ln is Lane.LAYOUT] + to_layout)
        ocr = [p for p, ln in lanes.items() if ln is Lane.OCR]
        if layout:
            t0 = time.perf_counter()
            if dl is not None:
                ocr += _docling_lane(ctx, dl, layout, st, Lane.LAYOUT)
            else:
                retry = [p for p in layout if p not in to_layout]
                for p in retry:
                    st.fallback(p, Lane.LAYOUT, Lane.TEXT, "docling_unavailable")
                ocr += _text_lane(ctx, pdf, retry, st, Lane.LAYOUT) + to_layout
            st.seconds["layout"] = time.perf_counter() - t0
        if ocr:
            t0 = time.perf_counter()
            if dl is not None:
                layer = set(layout)  # pages with a text layer: the text lane is their last resort
                lost = _docling_lane(ctx, dl, sorted(set(ocr)), st, Lane.OCR)
                for p in lost:
                    st.elements[p], st.final[p] = [], Lane.OCR
                last = [p for p in lost if p in layer]
                for p in last:
                    st.fallback(p, Lane.OCR, Lane.TEXT, "text_layer")
                _text_lane(ctx, pdf, last, st, Lane.OCR)
            else:
                for p in sorted(set(ocr)):
                    st.fallback(p, Lane.OCR, None, "docling_unavailable")
                    st.elements[p], st.final[p] = [], Lane.OCR
            st.seconds["ocr"] = time.perf_counter() - t0
    finally:
        pdf.close()
        if dl is not None and hasattr(dl, "close"):
            dl.close()  # a fresh Docling process per document (determinism, see docling_lane.convert_range)

    geoms: list[PageGeom] = []
    elements: list[Element] = []
    empty: list[int] = []
    for t in triage.pages:
        els = st.elements.get(t.page, [])
        has_text = any(e.text.strip() for e in els)
        if not has_text:
            empty.append(t.page)
        geoms.append(
            PageGeom(
                page=t.page,
                width=t.width,
                height=t.height,
                lane=st.final.get(t.page, t.lane),
                empty=not has_text,
            )
        )
        elements.extend(_clean(e) for e in els)
    if not any(e.text.strip() for e in elements):
        raise IngestFailure(IngestError.CONVERT_FAILED if st.errors else IngestError.EMPTY_DOCUMENT)

    fallback_pages = sorted({f["page"] for f in st.fallbacks})
    rec.notes.extend(f"{IngestWarning.LANE_FALLBACK.value}:{p}" for p in fallback_pages)
    rec.notes.extend(f"{IngestWarning.EMPTY_PAGE.value}:{p}" for p in empty if lanes.get(p) is not Lane.SKIP)
    if rec.notes:
        rec.status = StageStatus.WARN
    lane_pages: dict[str, int] = {}
    for g in geoms:
        lane_pages[g.lane.value] = lane_pages.get(g.lane.value, 0) + 1
    lane_pages = dict(sorted(lane_pages.items()))
    seconds = {k: round(v, 3) for k, v in sorted(st.seconds.items())}
    rec.input = {"pages": len(triage.pages), "lanes": dict(sorted(triage.lanes.items()))}
    rec.output = {
        "elements": len(elements),
        "chars": sum(len(e.text) for e in elements),
        "lane_pages": lane_pages,
        "lane_seconds": seconds,
        "empty_pages": len(empty),
        "fallbacks": len(st.fallbacks),
    }
    rec.detail = ConvertDetail(
        lane_pages=lane_pages,
        lane_seconds=seconds,
        fallbacks=st.fallbacks,
        empty_pages=empty,
        docling=st.docling,
    ).model_dump(mode="json")
    return ConvertResult(pages=geoms, elements=elements, lane_seconds={}, docling=st.docling)
