"""P2-A on the committed A01 sample (CI text lane): pages 1, 178 and 490 through the text lane and normalise."""

from pathlib import Path

import pypdfium2 as pdfium
import pytest

from footnote.ingest import model as m
from footnote.ingest import normalise as nz
from footnote.ingest.lanes import text_lane

ROOT = Path(__file__).resolve().parents[3]
A01 = ROOT / "data" / "samples" / "A01_bgb.pdf"
PAGES = (1, 178, 490)
HEADER = ("Ein Service des Bundesministerium der Justiz", "www.gesetze-im-internet.de")
ABS1 = "(1) Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats"


@pytest.fixture(scope="module")
def a01():
    from footnote.settings import get_settings

    s = get_settings()
    pdf = pdfium.PdfDocument(A01.read_bytes())
    els = [e for p, page_els in text_lane.read_pages(pdf, list(PAGES)).items() for e in page_els]
    geoms = [m.PageGeom(page=p, width=595.28, height=841.89, lane=m.Lane.TEXT) for p in PAGES]
    conv = m.ConvertResult(pages=geoms, elements=els)
    res, _ = nz.run_steps(conv, nz.load_config(str(s.resolve(s.paths.normalise_path))))
    return conv, res


def test_header_footer_removed_and_printed_pages(a01):
    conv, res = a01
    raw = "\n".join(e.text for e in conv.elements)
    assert all(h in raw for h in HEADER) and "- Seite 178 von 490 -" in raw
    doc = m.assemble(res)
    assert all(h not in doc.text for h in HEADER) and "Seite 178 von 490" not in doc.text
    assert res.printed_pages == {1: "1", 178: "178", 490: "490"}
    assert doc.page_map.printed(2) == "178"  # spans are in page order: index 1 is PDF page 178


def test_573c_on_page_178(a01):
    _, res = a01
    doc = m.assemble(res)
    page = doc.text.split(m.PAGE_SEP)[1]
    head = page.index("§ 573c Fristen der ordentlichen Kündigung")
    assert page[head:].split("\n")[1] == ABS1
    abs4 = "(4) Eine zum Nachteil des Mieters von Absatz 1 oder 3 abweichende Vereinbarung ist unwirksam."
    assert abs4 in page and "(+++ § 573c: Zur Anwendung vgl. § 578 Abs. 3 Satz 1 +++)" in page
    hd = next(e for e in res.elements if e.text.startswith("§ 573c"))
    assert hd.page == 178 and hd.kind is m.ElementKind.HEADING and hd.bold


def test_word_boxes_match_the_text(a01):
    _, res = a01
    doc = m.assemble(res)
    for span in doc.page_map.spans:
        text = doc.text[span.char_start : span.char_end]
        assert len(span.words) > 300
        for s, e, x0, y0, x1, y1 in span.words:
            w = text[s:e]
            assert w and not any(c.isspace() for c in w)
            assert 0 <= x0 < x1 <= span.width + 1 and 0 <= y0 < y1 <= span.height + 1
        assert " ".join(text[s:e] for s, e, *_ in span.words) == " ".join(text.split())
