"""Local-corpus goldens (data/corpus fetched; layout/OCR lanes need the `ingest` extra). Skip in CI."""

import pytest

from footnote.ingest import model as m

from .conftest import leaf


@pytest.mark.skip(reason="P2-B: unskip when the English statute chunker lands")
def test_a14_section_573c_subsection_1_on_pdf_page_157(golden):
    md = golden("A14", "metadata")[6]
    c = leaf(md.chunks, section="573c", para="1")
    assert c.page_start == 157 and c.text.startswith(
        "Notice of termination is permissible at the latest on the third"
    )
    assert (c.anchors.label or "").startswith("Section 573c") and md.meta.language == "en"


@pytest.mark.skip(reason="P2-A: unskip when the OCR lane lands")
def test_a13_scan_goes_to_the_ocr_lane(golden):
    pytest.importorskip("docling")
    arts = golden("A13", "normalise")
    assert [p.lane for p in arts[1].pages] == [m.Lane.OCR]
    assert sum(len(e.text) for e in arts[3].elements) > 500


@pytest.mark.skip(reason="P2-A: unskip when the partial lane lands")
def test_b15_partial_page_2_is_ocr(golden):
    pytest.importorskip("docling")
    t = golden("B15", "triage")[1]
    assert t.page_count == 2 and t.pages[1].lane is m.Lane.OCR and t.pages[0].lane is not m.Lane.SKIP


def test_unsearchable_docs_are_ready_without_chunks(golden):
    from footnote.db.pool import ping

    if not ping():
        pytest.skip("Postgres not reachable (the store stage writes the row)")
    for key in ("B29", "C08", "C20"):
        st = golden(key, "store")[8]
        assert (st.status, st.searchable, st.leaves, st.parents) == ("ready", False, 0, 0)
