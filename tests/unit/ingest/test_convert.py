"""P2-A convert: text lane elements, word boxes, superscripts, margin numbers, fallbacks, canary, failure codes."""

import importlib.util
import logging
import sys
from pathlib import Path

import pytest

from footnote.ingest import convert as cv
from footnote.ingest import model as m
from footnote.ingest import triage as tr
from footnote.runs.stage import StageTimer


def _pdfgen():
    spec = importlib.util.spec_from_file_location(
        "pdfgen_a", Path(__file__).parent / "fixtures" / "a" / "pdfgen.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules["pdfgen_a"] = mod
    spec.loader.exec_module(mod)
    return mod


g = _pdfgen()


def _ctx(settings, data: bytes, tmp_path) -> m.DocContext:
    src = m.DocSource(document_id="0" * 8, scope="session", name="up.pdf", sha256="0" * 64, bytes=len(data))
    p = tmp_path / "doc.pdf"
    p.write_bytes(data)
    return m.DocContext(source=src, pdf=data, pdf_path=p, workdir=tmp_path, settings=settings, job="t")


def _run(settings, data, tmp_path, monkeypatch, docling=None):
    monkeypatch.setattr(cv, "_docling", lambda settings: docling)
    ctx = _ctx(settings, data, tmp_path)
    t = tr.triage(ctx, StageTimer(1, "triage"))
    rec = StageTimer(2, "convert")
    return t, cv.convert(ctx, rec, t), rec


def test_text_lane_elements_words_superscript_margin(settings, tmp_path, monkeypatch):
    items = [
        g.Text("§ 5 Fristen", 50, 100, 10, "Helvetica-Bold"),
        g.Text("(1) Die Kündigung ist zulässig.", 50, 114),
        g.Text("2", 50, 126, 6),  # superscript Satz number, raised
        g.Text("Die Frist beträgt drei Monate.", 54, 128),
        g.Text("12", 20, 160),  # margin number left of the body column
        g.Text("Randnummer Absatz Text.", 50, 160),
    ]
    _, res, rec = _run(settings, g.make_pdf([items]), tmp_path, monkeypatch)
    els = res.elements
    assert [e.text for e in els] == [
        "§ 5 Fristen",
        "(1) Die Kündigung ist zulässig.",
        "²Die Frist beträgt drei Monate.",
        "12",
        "Randnummer Absatz Text.",
    ]
    assert els[0].kind is m.ElementKind.HEADING and els[0].bold
    assert els[3].kind is m.ElementKind.MARGIN and els[4].kind is m.ElementKind.TEXT
    assert [e.order for e in els] == list(range(5)) and all(e.lane is m.Lane.TEXT for e in els)
    for e in els:  # word boxes: non-space runs, boxes inside the element box, top-left origin
        assert [e.text[w.start : w.end] for w in e.words] == e.text.split()
        for w in e.words:
            assert e.bbox[0] <= w.box[0] <= w.box[2] <= e.bbox[2] + 0.01
            assert e.bbox[1] <= w.box[1] < w.box[3] <= e.bbox[3] + 0.01
    assert 90 < els[0].bbox[1] < els[1].bbox[1] < 842
    assert res.pages[0].lane is m.Lane.TEXT and not res.pages[0].empty and res.lane_seconds == {}
    assert rec.status.value == "ok" and rec.output["lane_pages"] == {"text": 1}


def test_without_docling_layout_falls_back_to_text_and_ocr_page_is_listed(settings, tmp_path, monkeypatch):
    left = [f"Linke Spalte {i} Text" for i in range(30)]
    right = [f"Rechte Spalte {i} Text" for i in range(30)]
    data = g.make_pdf([g.lines(left, x=50) + g.lines(right, x=320), [g.Image(0, 0, 595, 842)], []])
    t, res, rec = _run(settings, data, tmp_path, monkeypatch)
    assert [p.lane for p in t.pages] == [m.Lane.LAYOUT, m.Lane.OCR, m.Lane.SKIP]
    assert [p.lane for p in res.pages] == [m.Lane.TEXT, m.Lane.OCR, m.Lane.SKIP]
    assert [p.empty for p in res.pages] == [False, True, True]
    assert rec.notes == ["lane_fallback:1", "lane_fallback:2", "empty_page:2"] and rec.status.value == "warn"
    d = m.ConvertDetail.model_validate(rec.detail)
    assert d.empty_pages == [2, 3] and {f["code"] for f in d.fallbacks} == {"docling_unavailable"}
    assert m.warning_counts(rec.notes) == {"empty_page": 1, "lane_fallback": 2}


class _FakeDocling:
    """Layout raises, OCR returns one element: the chain layout -> ocr is taken."""

    def __init__(self):
        self.calls = []

    def convert_range(self, ctx, start, end, *, ocr):
        self.calls.append((start, end, ocr))
        if not ocr:
            raise RuntimeError("layout model broke with CANARY-9 text")
        return {
            p: [
                m.Element(
                    page=p,
                    order=0,
                    kind=m.ElementKind.TEXT,
                    text="OCR Text",
                    bbox=(1, 1, 9, 9),
                    lane=m.Lane.OCR,
                )
            ]
            for p in range(start, end + 1)
        }

    def versions(self, settings):
        return {"docling": "x"}


def test_layout_error_falls_to_ocr(settings, tmp_path, monkeypatch):
    left = [f"Linke Spalte {i} Text" for i in range(30)]
    right = [f"Rechte Spalte {i} Text" for i in range(30)]
    fake = _FakeDocling()
    _, res, rec = _run(
        settings, g.make_pdf([g.lines(left) + g.lines(right, x=320)] * 2), tmp_path, monkeypatch, fake
    )
    assert fake.calls == [(1, 2, False), (1, 2, True)]
    assert [p.lane for p in res.pages] == [m.Lane.OCR, m.Lane.OCR] and res.docling == {"docling": "x"}
    d = m.ConvertDetail.model_validate(rec.detail)
    assert d.fallbacks[0] == {"page": 1, "from": "layout", "to": "ocr", "code": "exception:RuntimeError"}
    assert "CANARY" not in repr((rec.notes, rec.input, rec.output, rec.detail))


def test_empty_document(settings, tmp_path, monkeypatch):
    with pytest.raises(m.IngestFailure) as e:
        _run(settings, g.make_pdf([[], []]), tmp_path, monkeypatch)
    assert e.value.code is m.IngestError.EMPTY_DOCUMENT


def test_canary_never_reaches_notes_counts_or_logs(settings, tmp_path, monkeypatch, caplog):
    canary = "KANARIE-4471-ZEUGE"
    lines = [f"Vertrag {canary} Absatz {i} mit Text über die Miete." for i in range(20)]
    caplog.set_level(logging.DEBUG)
    _t, res, rec = _run(settings, g.make_pdf([g.lines(lines)]), tmp_path, monkeypatch)
    assert any(canary in e.text for e in res.elements)  # the text is there (artefact, encrypted for uploads)
    trec = StageTimer(1, "triage")
    tr.triage(_ctx(settings, g.make_pdf([g.lines(lines)]), tmp_path), trec)
    for r in (rec, trec):
        assert canary not in repr((r.notes, r.input, r.output))
    assert canary not in caplog.text


def test_digits_set_like_their_letters_are_not_superscripts(settings, tmp_path, monkeypatch):
    items = [
        g.Text("Seite 5", 50, 60, 6.5),  # small header beside a large title on the same row
        g.Text("Grosser Titel der Seite", 200, 62, 12),
        g.Text("Wilhelmstrasse 97", 50, 100, 9),
        g.Text("Briefkopf Name", 200, 102, 12),
    ]
    _, res, _ = _run(settings, g.make_pdf([items]), tmp_path, monkeypatch)
    text = " ".join(e.text for e in res.elements)
    assert "Seite 5" in text and "Wilhelmstrasse 97" in text
    assert not any(c in text for c in "⁰¹²³⁴⁵⁶⁷⁸⁹")


def test_lone_surrogates_become_replacement_chars():
    el = m.Element(
        page=1, order=0, kind=m.ElementKind.TEXT, text="a\ud835b", bbox=(1, 1, 9, 9), lane=m.Lane.TEXT
    )
    out = cv._clean(el)
    assert out.text == "a\ufffdb" and len(out.text) == len(el.text)
    out.model_dump_json().encode("utf-8")  # encodable now
    assert cv._clean(out) is out


class _BrokenDocling(_FakeDocling):
    def convert_range(self, ctx, start, end, *, ocr):
        self.calls.append((start, end, ocr))
        raise RuntimeError("model runtime missing")


def test_text_layer_is_the_last_resort_when_docling_fails(settings, tmp_path, monkeypatch):
    left = [f"Linke Spalte {i} Text" for i in range(30)]
    right = [f"Rechte Spalte {i} Text" for i in range(30)]
    _, res, rec = _run(
        settings, g.make_pdf([g.lines(left) + g.lines(right, x=320)]), tmp_path, monkeypatch, _BrokenDocling()
    )
    assert [p.lane for p in res.pages] == [m.Lane.TEXT] and not res.pages[0].empty
    d = m.ConvertDetail.model_validate(rec.detail)
    assert [f["code"] for f in d.fallbacks] == [
        "exception:RuntimeError",
        "exception:RuntimeError",
        "text_layer",
    ]
    assert d.empty_pages == [] and "Linke Spalte 3 Text" in [e.text for e in res.elements]
