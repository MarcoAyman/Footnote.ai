"""Synthetic PDFs for the ingest unit tests (pypdfium2 only, standard-14 fonts, synthetic text).

`make_pdf(pages)`: each page is a list of `Text(...)`/`Image(...)` items; y is measured from the TOP of the page.
"""

from __future__ import annotations

import ctypes
import io
from dataclasses import dataclass

import pypdfium2 as pdfium
import pypdfium2.raw as R

W, H = 595.0, 842.0


@dataclass
class Text:
    text: str
    x: float
    y: float  # baseline, from the top
    size: float = 10.0
    font: str = "Helvetica"


@dataclass
class Image:
    x0: float
    y0: float  # top, from the top
    x1: float
    y1: float


def _text(pdf: pdfium.PdfDocument, page, item: Text) -> None:
    obj = R.FPDFPageObj_NewTextObj(pdf.raw, item.font.encode(), ctypes.c_float(item.size))
    data = (item.text + "\0").encode("utf-16-le")
    arr = (ctypes.c_ushort * (len(data) // 2)).from_buffer_copy(data)
    R.FPDFText_SetText(obj, arr)
    R.FPDFPageObj_Transform(obj, 1, 0, 0, 1, item.x, H - item.y)
    R.FPDFPage_InsertObject(page.raw, obj)


def _image(pdf: pdfium.PdfDocument, page, item: Image) -> None:
    bitmap = pdfium.PdfBitmap.new_native(8, 8, R.FPDFBitmap_BGRA)
    bitmap.fill_rect((40, 40, 40, 255), 0, 0, 8, 8)
    obj = R.FPDFPageObj_NewImageObj(pdf.raw)
    R.FPDFImageObj_SetBitmap(None, 0, obj, bitmap.raw)
    w, h = item.x1 - item.x0, item.y1 - item.y0
    R.FPDFImageObj_SetMatrix(obj, w, 0, 0, h, item.x0, H - item.y1)
    R.FPDFPage_InsertObject(page.raw, obj)


def make_pdf(pages: list[list[Text | Image]]) -> bytes:
    pdf = pdfium.PdfDocument.new()
    for items in pages:
        page = pdf.new_page(W, H)
        for item in items:
            if isinstance(item, Text):
                _text(pdf, page, item)
            else:
                _image(pdf, page, item)
        R.FPDFPage_GenerateContent(page.raw)
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def lines(texts: list[str], *, x: float = 50.0, top: float = 100.0, step: float = 14.0, size: float = 10.0):
    """One Text per line, top to bottom."""
    return [Text(t, x, top + i * step, size) for i, t in enumerate(texts)]
