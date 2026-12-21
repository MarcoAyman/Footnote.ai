"""Layout + OCR lanes (I2, decision P5): Docling on CPU, models offline, RapidOCR for scans. Owner: P2-A.

`convert_range(ctx, start, end, ocr=...)` converts one contiguous page range and returns `{page: [Element]}`:

- layout lane (`ocr=False`): Docling's layout model + TableFormer over the PDF text layer (columns, tables);
- OCR lane (`ocr=True`): the same pipeline with full-page RapidOCR (onnxruntime, `ingest.ocr_languages[0]`).

Models come from `ingest.docling_artifacts_dir` (`make docling-models`, `models.json` written there); without that
manifest the lane reports itself unavailable and convert falls back (note `docling_unavailable`). Docling runs with
TMPDIR/TEMP/TMP pointed at `ctx.workdir` (P15) so nothing clear lands outside the job's /dev/shm directory.

Element text is verbatim: Docling's line joining is replaced by a plain one (see `_verbatim_lines`). Labels map to
`ElementKind` (section_header/title -> HEADING, page_header/page_footer -> PAGE_HEADER/PAGE_FOOTER,
table -> TABLE with rows "a | b" joined by "\\n", footnote, caption, list_item). Boxes are PDF points, top-left
origin. Word boxes come from Docling's page cells (word cells of the text layer, OCR text lines on scans), each cell
split into whitespace tokens with a proportional x split, and matched in order against the element text; a token
that is not found gets no box (P4 falls back to the line/element box).
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import json
import re
from io import BytesIO
from pathlib import Path
from typing import Any

from footnote.ingest.model import DocContext, Element, ElementKind, Lane, WordBox
from footnote.ingest.tmp import tmpdir_env

MANIFEST = "models.json"
NUM_THREADS = 4  # fixed CPU thread count: same floats run to run (P4 determinism)
_WS = re.compile(r"\S+")
_CONVERTERS: dict[tuple[str, bool, str], Any] = {}

_KIND = {
    "section_header": ElementKind.HEADING,
    "title": ElementKind.HEADING,
    "page_header": ElementKind.PAGE_HEADER,
    "page_footer": ElementKind.PAGE_FOOTER,
    "table": ElementKind.TABLE,
    "document_index": ElementKind.TABLE,
    "footnote": ElementKind.FOOTNOTE,
    "caption": ElementKind.CAPTION,
    "list_item": ElementKind.LIST_ITEM,
}
_SKIP = {"picture", "chart", "formula_image"}  # no text of their own (text inside pictures is traversed)


def _artifacts(settings) -> Path:
    return Path(settings.resolve(settings.ingest.docling_artifacts_dir))


@functools.cache
def runtime_ok() -> bool:
    """The model runtimes load: torchvision (layout + TableFormer) and onnxruntime (RapidOCR). A torchvision wheel
    built for another torch fails at import; then the lanes count as unavailable (layout pages are read by the text
    lane) instead of failing every page."""
    try:
        import onnxruntime  # noqa: F401
        import torchvision  # noqa: F401
    except Exception:  # noqa: BLE001 - any import failure means the runtime is unusable
        return False
    return True


def available(settings) -> bool:
    """Docling importable, its runtimes loadable and the pinned models present (models.json, `make docling-models`)."""
    if importlib.util.find_spec("docling") is None or not (_artifacts(settings) / MANIFEST).is_file():
        return False
    return runtime_ok()


def versions(settings) -> dict[str, str]:
    """Docling + model versions for ConvertDetail.docling: package versions, repo revisions, resolved HF commits and
    one sha256 over the per-file model hashes."""
    man = json.loads((_artifacts(settings) / MANIFEST).read_text(encoding="utf-8"))
    out = {k: str(v) for k, v in man.items() if isinstance(v, str)}
    for folder, commit in sorted(man.get("commits", {}).items()):
        out[f"commit:{folder}"] = commit
    files = json.dumps(man.get("files", {}), sort_keys=True, separators=(",", ":"))
    out["models_sha256"] = hashlib.sha256(files.encode()).hexdigest()
    return dict(sorted(out.items()))


def _ocr_lang(settings) -> str:
    langs = list(settings.ingest.ocr_languages or [])
    return f"iso:{langs[0]}" if langs else "iso:de"


def _verbatim_lines(self, lines: list[str]) -> str:
    """Docling's PageAssembleModel.sanitize_text, verbatim: the cluster's lines joined by one space.

    Docling's own version drops line-end hyphens by English rules ("Ein-" + "und" -> "Einund") and replaces
    typographic characters with ASCII („…“ -> "…"), so quotes would no longer be verbatim. Normalise does both jobs
    German-aware and records every edit in its ledger (P1: one offset space).
    """
    return " ".join(ln for ln in lines if ln)


def _install_verbatim_text() -> None:
    from docling.models.stages.page_assemble.page_assemble_model import PageAssembleModel

    PageAssembleModel.sanitize_text = (
        _verbatim_lines  # process-global, idempotent: only this lane runs Docling
    )


def _converter(settings, *, ocr: bool):
    """One cached DocumentConverter per (models dir, lane, OCR language): model loading costs seconds."""
    art = _artifacts(settings)
    key = (str(art), ocr, _ocr_lang(settings))
    if key in _CONVERTERS:
        return _CONVERTERS[key]
    from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    _install_verbatim_text()
    opts = PdfPipelineOptions(
        artifacts_path=art,
        do_ocr=ocr,
        do_table_structure=False,  # table rows come from the page cells (`_table_rows`): fast, nothing dropped
        generate_parsed_pages=True,  # keep page cells: word boxes
        accelerator_options=AcceleratorOptions(
            device=settings.ingest.docling_device, num_threads=NUM_THREADS
        ),
    )
    if ocr:
        opts.ocr_options = RapidOcrOptions(lang=[key[2]], backend="onnxruntime", force_full_page_ocr=True)
    # pypdfium2 backend: the same text layer as the text lane, verbatim ("„…“"); docling-parse folds quotes to ASCII
    fmt = PdfFormatOption(pipeline_options=opts, backend=PyPdfiumDocumentBackend)
    conv = DocumentConverter(format_options={InputFormat.PDF: fmt})
    _CONVERTERS[key] = conv
    return conv


def _r(v: float) -> float:
    return round(float(v), 2)


def _tl(bbox, height: float) -> tuple[float, float, float, float]:
    """Docling box -> (x0, y0, x1, y1) PDF points, top-left origin."""
    b = bbox.to_top_left_origin(height)
    return (_r(b.l), _r(b.t), _r(b.r), _r(b.b))


def _cell_tokens(cells, height: float) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Whitespace tokens of page cells in reading position (top, left), each with a proportional box."""
    rows = []
    for c in cells:
        text = c.text or ""
        if not text.strip():
            continue
        x0, y0, x1, y1 = _tl(c.rect.to_bounding_box(), height)
        rows.append((y0, x0, text, (x0, y0, x1, y1)))
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    for _, _, text, (x0, y0, x1, y1) in sorted(rows, key=lambda r: (r[0], r[1])):
        n = max(len(text), 1)
        w = (x1 - x0) / n
        for m in _WS.finditer(text):
            out.append((m.group(), (_r(x0 + w * m.start()), y0, _r(x0 + w * m.end()), y1)))
    return out


def _inside(box, outer, tol: float = 1.5) -> bool:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return outer[0] - tol <= cx <= outer[2] + tol and outer[1] - tol <= cy <= outer[3] + tol


def _words(text: str, bbox, tokens) -> list[WordBox]:
    """Match cell tokens inside bbox, in order, against text; unmatched tokens get no box."""
    words: list[WordBox] = []
    cur = 0
    for tok, box in tokens:
        if not _inside(box, bbox):
            continue
        i = text.find(tok, cur)
        if i < 0 or i - cur > 3 * len(tok) + 8:
            continue
        words.append(WordBox(start=i, end=i + len(tok), box=box))
        cur = i + len(tok)
    return words


def _table_text(item, doc) -> str:
    rows = []
    for row in item.data.grid:
        cells, last = [], None
        for cell in row:
            key = (cell.start_row_offset_idx, cell.start_col_offset_idx)
            if key == last:
                continue  # spanning cell repeated across the grid
            last = key
            cells.append(" ".join((cell.text or "").split()))
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def _table_rows(bbox, cells, height: float) -> str:
    """Table text from the page cells inside the table box: rows by vertical overlap, cells left to right, "a | b"
    per row (5.1 F6 atomic row records). Used instead of TableFormer, which costs 10-30 s per table page on CPU and
    drops cells it cannot place in its grid."""
    boxes = []
    for c in cells:
        text = " ".join((c.text or "").split())
        if not text:
            continue
        box = _tl(c.rect.to_bounding_box(), height)
        if _inside(box, bbox):
            boxes.append((box, text))
    rows: list[list[tuple[tuple[float, float, float, float], str]]] = []
    for box, text in sorted(boxes, key=lambda b: (b[0][1], b[0][0])):
        mid = (box[1] + box[3]) / 2
        if rows and rows[-1][0][0][1] <= mid <= max(b[3] for b, _ in rows[-1]):
            rows[-1].append((box, text))
        else:
            rows.append([(box, text)])
    return "\n".join(" | ".join(t for _, t in sorted(r, key=lambda b: b[0][0])) for r in rows)


def _cells_by_page(res) -> dict[int, tuple[float, list]]:
    """1-based page -> (height, cells): word cells of the text layer, else text lines (OCR)."""
    out: dict[int, tuple[float, list]] = {}
    for page in res.pages:
        pp = page.parsed_page
        if pp is None or page.size is None:
            continue
        cells = [c for c in pp.word_cells if not getattr(c, "from_ocr", False)] if pp.word_cells else []
        if not cells:
            cells = list(pp.textline_cells)
        out[int(page.page_no)] = (float(page.size.height), cells)  # 1-based in docling 2.159
    return out


def elements_from_result(res, start: int, end: int, lane: Lane) -> dict[int, list[Element]]:
    """Docling ConversionResult -> {page: [Element]} in Docling's reading order (pages start..end, 1-based).

    A table without a TableFormer grid takes its rows from the page cells inside its box; text items whose centre
    lies inside such a table are then dropped (their text is already in the rows)."""
    from docling_core.types.doc import ContentLayer, TableItem

    doc = res.document
    cells = _cells_by_page(res)
    tokens = {p: _cell_tokens(c, h) for p, (h, c) in cells.items()}
    out: dict[int, list[Element]] = {p: [] for p in range(start, end + 1)}
    layers = {ContentLayer.BODY, ContentLayer.FURNITURE}

    def height_of(page: int) -> float:
        return float(doc.pages[page].size.height) if page in doc.pages else cells.get(page, (0.0, []))[0]

    items = []
    tables: dict[int, list[tuple[float, float, float, float]]] = {}
    for item, _level in doc.iterate_items(traverse_pictures=True, included_content_layers=layers):
        label = str(getattr(item, "label", "") or "")
        if label in _SKIP or not getattr(item, "prov", None):
            continue
        page = int(item.prov[0].page_no)
        if page not in out:
            continue
        bbox = _tl(item.prov[0].bbox, height_of(page))
        if isinstance(item, TableItem):
            text = _table_text(item, doc)
            if not text:
                text = _table_rows(bbox, cells.get(page, (0.0, []))[1], height_of(page))
                tables.setdefault(page, []).append(bbox)
        else:
            text = " ".join((getattr(item, "text", "") or "").split())
        if text:
            items.append((page, label, bbox, text, isinstance(item, TableItem)))
    for page, label, bbox, text, is_table in items:
        if not is_table and any(_inside(bbox, t, tol=0.0) for t in tables.get(page, [])):
            continue
        kind = _KIND.get(label, ElementKind.TEXT)
        out[page].append(
            Element(
                page=page,
                order=len(out[page]),
                kind=kind,
                text=text,
                bbox=bbox,
                lane=lane,
                words=_words(text, bbox, tokens.get(page, [])),
            )
        )
    return out


def convert_range(ctx: DocContext, start: int, end: int, *, ocr: bool) -> dict[int, list[Element]]:
    """Convert PDF pages start..end (1-based, inclusive) with Docling; raises on a failed conversion (the caller
    falls back to the next lane and never records the message)."""
    from docling.datamodel.base_models import ConversionStatus, DocumentStream

    conv = _converter(ctx.settings, ocr=ocr)
    with tmpdir_env(ctx.workdir):
        res = conv.convert(
            DocumentStream(name="doc.pdf", stream=BytesIO(ctx.pdf)),
            page_range=(start, end),
            raises_on_error=True,
        )
        if res.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
            raise RuntimeError("docling_conversion_failed")
        return elements_from_result(res, start, end, Lane.OCR if ocr else Lane.LAYOUT)
