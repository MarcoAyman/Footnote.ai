"""P2-A Docling lanes: page ranges, model versions, word-box alignment, TMPDIR confinement (fake and real Docling)."""

import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from footnote.ingest import convert as cv
from footnote.ingest import model as m
from footnote.ingest import triage as tr
from footnote.ingest.lanes import docling_lane as dl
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


def _fake_settings(art: Path) -> SimpleNamespace:
    ingest = SimpleNamespace(docling_artifacts_dir=str(art), ocr_languages=["de", "en"], docling_device="cpu")
    return SimpleNamespace(ingest=ingest, resolve=lambda p: Path(p))


def _ctx(settings, data: bytes, workdir: Path) -> m.DocContext:
    src = m.DocSource(document_id="0" * 8, scope="session", name="up.pdf", sha256="0" * 64, bytes=len(data))
    p = workdir / "doc.pdf"
    p.write_bytes(data)
    return m.DocContext(source=src, pdf=data, pdf_path=p, workdir=workdir, settings=settings, job="t")


def test_ranges_are_contiguous_and_capped():
    assert cv._ranges(list(range(1, 41))) == [(1, 16), (17, 32), (33, 40)]
    assert cv._ranges([7, 3, 4, 9]) == [(3, 4), (7, 7), (9, 9)]


def test_available_and_versions_from_the_manifest(tmp_path):
    s = _fake_settings(tmp_path)
    if importlib.util.find_spec("docling") is not None:
        assert not dl.available(s)  # no models.json yet
    man = {
        "docling": "2.159.1",
        "layout": "repo/layout@main",
        "commits": {"repo--layout": "abc123"},
        "files": {"b.bin": "22", "a.bin": "11"},
    }
    (tmp_path / dl.MANIFEST).write_text(json.dumps(man), encoding="utf-8")
    if importlib.util.find_spec("docling") is not None:
        assert dl.available(s) == dl.runtime_ok()
    v = dl.versions(s)
    assert v["docling"] == "2.159.1" and v["commit:repo--layout"] == "abc123" and "files" not in v
    assert len(v["models_sha256"]) == 64 and list(v) == sorted(v)


def test_word_boxes_align_with_element_text():
    pytest.importorskip("docling_core")
    from docling_core.types.doc import BoundingBox, CoordOrigin

    def cell(text, l, t, r, b):
        box = BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.TOPLEFT)
        return SimpleNamespace(text=text, rect=SimpleNamespace(to_bounding_box=lambda: box))

    cells = [cell("zweite Zeile", 50, 114, 110, 124), cell("Die  Miete wird", 50, 100, 125, 110)]
    toks = dl._cell_tokens(cells, 842.0)
    assert [t for t, _ in toks] == ["Die", "Miete", "wird", "zweite", "Zeile"]
    text = "Die Miete wird zweite Zeile"
    words = dl._words(text, (49.0, 99.0, 126.0, 125.0), toks)
    assert [text[w.start : w.end] for w in words] == ["Die", "Miete", "wird", "zweite", "Zeile"]
    assert words[0].box[0] == 50.0 and words[1].box[0] > words[0].box[2] - 1
    assert dl._words(text, (300.0, 300.0, 400.0, 400.0), toks) == []  # cells outside the element


def test_table_rows_from_cells():
    pytest.importorskip("docling_core")
    from docling_core.types.doc import BoundingBox, CoordOrigin

    def cell(text, l, t, r, b):
        box = BoundingBox(l=l, t=t, r=r, b=b, coord_origin=CoordOrigin.TOPLEFT)
        return SimpleNamespace(text=text, rect=SimpleNamespace(to_bounding_box=lambda: box))

    cells = [
        cell("Wert", 200, 100, 240, 110),
        cell("Kopf", 50, 101, 90, 111),
        cell("12,50  €", 200, 114, 240, 124),
        cell("Miete", 50, 114, 90, 124),
        cell("ausserhalb", 50, 400, 90, 410),
    ]
    [(kind, _box, text)] = dl._table_pieces((40.0, 95.0, 300.0, 130.0), cells, 842.0)
    assert kind is m.ElementKind.TABLE and text == "Kopf | Wert\nMiete | 12,50 €"

    left = [cell(f"linke Spalte Zeile {i} mit Text", 50, 100 + 12 * i, 250, 110 + 12 * i) for i in range(6)]
    right = [
        cell(f"rechte Spalte Zeile {i} mit Text", 270, 100 + 12 * i, 480, 110 + 12 * i) for i in range(6)
    ]
    pieces = dl._table_pieces((40.0, 95.0, 490.0, 200.0), left + right, 842.0)
    assert [k for k, _, _ in pieces] == [m.ElementKind.TEXT, m.ElementKind.TEXT]
    assert pieces[0][2].startswith("linke Spalte Zeile 0 mit Text linke Spalte Zeile 1")
    assert pieces[1][2].endswith("rechte Spalte Zeile 5 mit Text")


def test_unloadable_runtime_counts_as_unavailable(tmp_path, monkeypatch):
    (tmp_path / dl.MANIFEST).write_text("{}", encoding="utf-8")
    monkeypatch.setattr(dl, "runtime_ok", lambda: False)
    assert not dl.available(_fake_settings(tmp_path))


def test_convert_local_points_tmpdir_at_the_workdir(tmp_path, monkeypatch):
    pytest.importorskip("docling")
    from docling.datamodel.base_models import ConversionStatus

    seen = {}

    class _Conv:
        def convert(self, source, *, page_range, raises_on_error):
            fd, path = tempfile.mkstemp()
            os.close(fd)
            seen["tmp"], seen["env"], seen["range"] = Path(path), os.environ["TMPDIR"], page_range
            return SimpleNamespace(status=ConversionStatus.SUCCESS)

    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "outside"))
    monkeypatch.setattr(dl, "_converter", lambda cfg, *, ocr: _Conv())
    monkeypatch.setattr(dl, "elements_from_result", lambda res, s, e, lane: {s: []})
    cfg = dl._cfg(_fake_settings(tmp_path))
    assert dl.convert_local(b"%PDF-1.7", 2, 3, ocr=True, cfg=cfg, workdir=str(work)) == {2: []}
    assert seen["tmp"].parent == work and seen["env"] == str(work) and seen["range"] == (2, 3)
    assert os.environ["TMPDIR"] == str(tmp_path / "outside")  # restored


def test_real_docling_layout_lane_writes_only_into_the_workdir(settings, tmp_path, monkeypatch):
    if not dl.available(settings):
        pytest.skip("Docling models (make docling-models) or a loadable torchvision/onnxruntime missing")
    canary = "CANARY-73F1"
    left = [f"Linke Spalte {i} {canary} über die Miete" for i in range(25)]
    right = [f"Rechte Spalte {i} mit weiterem Text" for i in range(25)]
    data = g.make_pdf([g.lines(left) + g.lines(right, x=320)])
    outside, work = tmp_path / "outside", tmp_path / "work"
    outside.mkdir()
    work.mkdir()
    monkeypatch.setenv("TMPDIR", str(outside))
    monkeypatch.setattr(tempfile, "tempdir", str(outside))
    ctx = _ctx(settings, data, work)
    t = tr.triage(ctx, StageTimer(1, "triage"))
    assert [p.lane for p in t.pages] == [m.Lane.LAYOUT]
    rec = StageTimer(2, "convert")
    res = cv.convert(ctx, rec, t)
    assert [p.lane for p in res.pages] == [m.Lane.LAYOUT] and not res.pages[0].empty
    text = "\n".join(e.text for e in res.elements)
    assert "Linke Spalte 3" in text and "Rechte Spalte 3" in text
    assert all(e.lane is m.Lane.LAYOUT for e in res.elements)
    for e in res.elements:
        assert all(e.text[w.start : w.end].strip() for w in e.words)
    assert sum(len(e.words) for e in res.elements) > 50
    assert res.docling["docling"] == "2.159.1" and len(res.docling["models_sha256"]) == 64
    assert list(outside.iterdir()) == []  # nothing escaped the workdir
    leak = json.dumps([rec.notes, rec.input, rec.output, rec.detail], default=str)
    assert canary not in leak
