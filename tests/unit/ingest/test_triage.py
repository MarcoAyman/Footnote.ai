"""P2-A triage: lane rules on synthetic values, metrics on synthetic PDFs and A01 sample pages, failure codes."""

import importlib.util
import sys
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as R
import pytest

from footnote.ingest import model as m
from footnote.ingest import triage as tr
from footnote.runs.stage import StageTimer

ROOT = Path(__file__).resolve().parents[3]
A01 = ROOT / "data" / "samples" / "A01_bgb.pdf"


def _pdfgen():
    spec = importlib.util.spec_from_file_location(
        "pdfgen_a", Path(__file__).parent / "fixtures" / "a" / "pdfgen.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pdfgen_a"] = mod
    spec.loader.exec_module(mod)
    return mod


g = _pdfgen()


def _page(**kw) -> m.PageTriage:
    base = {
        "page": 1,
        "width": 595.0,
        "height": 842.0,
        "chars": 2000,
        "printable": 1.0,
        "wordlike": 0.95,
        "image_cover": 0.0,
        "columns": 1,
        "table_guess": False,
        "lane": m.Lane.TEXT,
    }
    return m.PageTriage(**{**base, **kw})


@pytest.mark.parametrize(
    ("kw", "lane"),
    [
        ({}, m.Lane.TEXT),
        ({"chars": 0}, m.Lane.SKIP),
        ({"chars": 5}, m.Lane.SKIP),
        ({"chars": 5, "image_cover": 0.2}, m.Lane.TEXT),  # thin text + small image: not blank, not a scan
        ({"chars": 0, "image_cover": 0.9}, m.Lane.OCR),
        ({"chars": 39, "image_cover": 0.5}, m.Lane.OCR),
        ({"chars": 40, "image_cover": 0.9}, m.Lane.TEXT),  # hidden OCR layer with enough text stays text
        ({"printable": 0.94}, m.Lane.OCR),
        ({"wordlike": 0.59}, m.Lane.OCR),
        ({"columns": 2}, m.Lane.LAYOUT),
        ({"table_guess": True}, m.Lane.LAYOUT),
        ({"columns": 2, "wordlike": 0.3}, m.Lane.OCR),  # a broken layer beats layout
    ],
)
def test_lane_rules(settings, kw, lane):
    assert tr.lane_for(_page(**kw), settings.ingest) is lane


def _doc(data: bytes):
    return pdfium.PdfDocument(data)


def test_synthetic_pages_get_their_lanes(settings):
    cfg = settings.ingest
    body = [f"Zeile {i} mit einem ganz normalen deutschen Satz über die Kündigung." for i in range(30)]
    left = [f"Linke Spalte {i} Text hier" for i in range(30)]
    right = [f"Rechte Spalte {i} Text dort" for i in range(30)]
    table = [g.Text(f"Zeile {i}", 50, 100 + 14 * i) for i in range(12)]
    table += [g.Text(f"{i * 100},00", 250, 100 + 14 * i) for i in range(12)]
    table += [g.Text(f"{i * 7} %", 450, 100 + 14 * i) for i in range(12)]
    data = g.make_pdf(
        [
            g.lines(body),
            [],
            [g.Image(0, 0, 595, 842)],
            g.lines(left, x=50) + g.lines(right, x=320),
            table,
            [g.Text("a" * 3, 50, 100)],
        ]
    )
    pdf = _doc(data)
    got = [tr.page_triage(pdf, p, cfg) for p in range(1, 7)]
    assert [t.lane for t in got] == [
        m.Lane.TEXT,
        m.Lane.SKIP,
        m.Lane.OCR,
        m.Lane.LAYOUT,
        m.Lane.LAYOUT,
        m.Lane.SKIP,
    ]
    assert got[0].chars > 1000 and got[0].printable == 1.0 and got[0].wordlike > 0.9
    assert got[2].image_cover == 1.0 and got[3].columns == 2 and got[4].table_guess


def test_a01_sample_pages_are_text_lane(settings):
    pdf = _doc(A01.read_bytes())
    for p in (1, 178, 490):
        t = tr.page_triage(pdf, p, settings.ingest)
        assert t.lane is m.Lane.TEXT and t.columns == 1 and not t.table_guess, p
        assert t.chars > 2000 and t.printable >= 0.99 and t.wordlike >= 0.9
        assert (round(t.width), round(t.height), t.rotation) == (595, 842, 0)


def _ctx(settings, data: bytes, tmp_path) -> m.DocContext:
    src = m.DocSource(document_id="0" * 8, scope="library", name="x.pdf", sha256="0" * 64, bytes=len(data))
    p = tmp_path / "x.pdf"
    p.write_bytes(data)
    return m.DocContext(source=src, pdf=data, pdf_path=p, workdir=tmp_path, settings=settings, job="t")


def test_triage_stage_record_holds_counts_only(settings, tmp_path):
    data = g.make_pdf([g.lines(["Geheimer Kanarienvogel Text CANARY-7731 steht hier."] * 3), []])
    rec = StageTimer(1, "triage")
    res = tr.triage(_ctx(settings, data, tmp_path), rec)
    assert res.page_count == 2 and res.lanes == {"skip": 1, "text": 1}
    assert rec.output["lanes"] == {"skip": 1, "text": 1} and rec.input["pages"] == 2
    blob = repr((rec.input, rec.output, rec.notes))
    assert "CANARY" not in blob and m.TriageDetail.model_validate(rec.detail).lanes == res.lanes


def test_broken_and_too_many_pages(make_settings, tmp_path):
    settings = make_settings({"ingest": {"max_pages": 2}})
    with pytest.raises(m.IngestFailure) as e:
        tr.triage(_ctx(settings, b"%PDF-1.7 not really", tmp_path), StageTimer(1, "triage"))
    assert e.value.code is m.IngestError.PDF_BROKEN
    data = g.make_pdf([g.lines(["Seite"]) for _ in range(3)])
    with pytest.raises(m.IngestFailure) as e:
        tr.triage(_ctx(settings, data, tmp_path), StageTimer(1, "triage"))
    assert e.value.code is m.IngestError.TOO_MANY_PAGES


def test_password_maps_to_pdf_encrypted(monkeypatch):
    def boom(*a, **k):
        raise pdfium.PdfiumError("secret detail", err_code=R.FPDF_ERR_PASSWORD)

    monkeypatch.setattr(tr.pdfium, "PdfDocument", boom)
    with pytest.raises(m.IngestFailure) as e:
        tr.open_pdf(b"%PDF")
    assert e.value.code is m.IngestError.PDF_ENCRYPTED and str(e.value) == "pdf_encrypted"


def test_narrow_gutter_columns_are_found_from_glyphs(settings):
    from footnote.ingest.lanes.pdfium_pages import page_glyphs, rows

    left = ["Linke Spalte mit Text"] * 30
    probe = tr.open_pdf(g.make_pdf([g.lines(left)]))
    x1 = max(s.x1 for r in rows(page_glyphs(probe, 1)) for s in r.segments)
    right = ["Rechte Spalte Text"] * 30
    pdf = tr.open_pdf(g.make_pdf([g.lines(left) + g.lines(right, x=x1 + 12)]))  # gutter < the segment gap
    page_rows = rows(page_glyphs(pdf, 1))
    assert all(len(r.segments) == 1 for r in page_rows)  # each row is one merged segment
    t = tr.page_triage(pdf, 1, settings.ingest)
    assert t.columns == 2 and t.lane is m.Lane.LAYOUT
