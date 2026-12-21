"""CI text lane goldens (core deps only: pypdfium2 + poppler; committed samples). Unskip as each stage lands.

Expected values were read from the PDFs with pdftotext on 2026-12-21 (P2 spine).
"""

import pytest

from footnote.ingest import model as m

from .conftest import A01, LEASE, leaf

A01_573C_ABS1 = (
    "Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats"
)
A01_573C_ABS4 = "Eine zum Nachteil des Mieters von Absatz 1 oder 3 abweichende Vereinbarung ist unwirksam."
LEASE_4_ABS1 = "Der Mieter kann das Mietverhältnis nur mit einer Kündigungsfrist von sechs Monaten"


@pytest.mark.skip(reason="P2-A: unskip when triage + convert land")
def test_a01_triage_text_lane(golden):
    t = golden(str(A01), "convert")[1]
    assert t.page_count == 490 and t.lanes.get("ocr", 0) == 0 and t.lanes.get("text", 0) >= 480


@pytest.mark.skip(reason="P2-A: unskip when normalise lands")
def test_a01_running_header_removed_and_printed_page_read(golden):
    n = golden(str(A01), "normalise")[3]
    doc = m.assemble(n)
    assert "Ein Service des Bundesministerium der Justiz" not in doc.text
    assert "www.gesetze-im-internet.de" not in doc.text.split(m.PAGE_SEP)[177]
    assert "Seite 178 von 490" not in doc.text
    assert doc.page_map.printed(178) == "178" and n.printed_pages[1] == "1"


@pytest.mark.skip(reason="P2-B: unskip when tree + chunk land")
def test_a01_573c_abs1_on_pdf_page_178(golden):
    ch = golden(str(A01), "chunk")[5]
    c = leaf(ch.chunks, section="573c", para="1")
    assert (c.page_start, c.page_end, c.printed_page) == (178, 178, "178")
    assert c.text.startswith(A01_573C_ABS1)
    assert c.anchors.law == "BGB" and c.trail[0] == "BGB" and c.trail[-2:] == ["§ 573c", "Abs. 1"]
    parent = next(x for x in ch.chunks if x.ordinal == c.parent_ordinal)
    assert parent.level == "parent" and parent.anchors.section == "573c" and parent.tokens <= 900


@pytest.mark.skip(reason="P2-B: unskip when tree + chunk land")
def test_a01_573c_abs4_present(golden):
    c = leaf(golden(str(A01), "chunk")[5].chunks, section="573c", para="4")
    assert c.page_start == 178 and c.text.startswith(A01_573C_ABS4)


@pytest.mark.skip(reason="P2-B: unskip when tree + chunk land")
def test_a01_editorial_note_is_flagged_not_anchored(golden):
    chunks = golden(str(A01), "chunk")[5].chunks
    ed = [
        c
        for c in chunks
        if "(+++ § 573c: Zur Anwendung vgl. § 578 Abs. 3 Satz 1 +++)" in c.text and c.level == "leaf"
    ]
    assert ed and all("editorial" in c.flags for c in ed)
    assert all("+++" not in c.text for c in chunks if c.anchors.section == "573c" and c.anchors.para == "4")


@pytest.mark.skip(reason="P2-B: unskip when chunk lands")
def test_a01_chunk_invariants(golden, settings):
    arts = golden(str(A01), "chunk")
    text, ch = arts[4].doc.text, arts[5]
    assert all(c.text == text[c.char_start : c.char_end] for c in ch.chunks)
    assert ch.coverage.gap_share <= settings.ingest.coverage_gap_warn
    assert max(c.tokens for c in ch.leaves()) <= settings.chunking.leaf_hard_max_tokens
    assert max(c.tokens for c in ch.chunks if c.level == "parent") <= settings.chunking.parent_cap_tokens
    assert [c.ordinal for c in ch.chunks] == list(range(len(ch.chunks)))


@pytest.mark.skip(reason="P2-B: unskip when metadata + probe land")
def test_a01_metadata_and_probe(golden, settings):
    md = golden(str(A01), "metadata")[6]
    assert (md.meta.law_abbr, md.meta.family, md.meta.language, md.meta.pages) == (
        "BGB",
        m.Family.F1,
        "de",
        490,
    )
    assert md.meta.title == "Bürgerliches Gesetzbuch (BGB)" and "23.7.2026" in (md.meta.stand or "")
    assert md.probe.applies and md.probe.share >= settings.ingest.probe_min_share
    assert md.probe.locator_share >= settings.ingest.locator_min_share
    c = leaf(md.chunks, section="573c", para="4")
    assert "BGB" not in c.ref_laws  # held, not cited


@pytest.mark.skip(reason="P2-B: unskip when tree + chunk land")
def test_lease_4_abs1_on_page_2(golden):
    arts = golden(str(LEASE), "metadata")
    c = leaf(arts[6].chunks, section="4", para="1")
    assert (c.page_start, c.printed_page) == (2, "2") and c.text.startswith(LEASE_4_ABS1)
    assert arts[4].family is m.Family.F9 and arts[5].chunker is m.Chunker.GENERIC
    assert "SYNTHETISCHES BEISPIEL - keine echten Personen - Seite 2" not in arts[4].doc.text
