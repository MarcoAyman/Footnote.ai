"""P2-A normalise: furniture + printed page, each text step, word boxes stay aligned, ledger, change-share warn."""

import pytest

from footnote.ingest import model as m
from footnote.ingest import normalise as nz
from footnote.runs.stage import StageTimer

H = 842.0


def _el(page, order, text, y=400.0, kind=m.ElementKind.TEXT, lane=m.Lane.TEXT, words=True):
    ws = []
    if words:
        pos = 0
        for part in text.split(" "):
            if part:
                ws.append(m.WordBox(start=pos, end=pos + len(part), box=(50.0 + pos, y, 55.0 + pos, y + 10)))
            pos += len(part) + 1
    return m.Element(
        page=page, order=order, kind=kind, text=text, bbox=(50.0, y, 500.0, y + 10), lane=lane, words=ws
    )


def _conv(elements, pages=None):
    pages = pages or sorted({e.page for e in elements})
    geoms = [m.PageGeom(page=p, width=595.0, height=H, lane=m.Lane.TEXT) for p in pages]
    return m.ConvertResult(pages=geoms, elements=elements)


@pytest.fixture
def cfg(settings):
    return nz.load_config(str(settings.resolve(settings.paths.normalise_path)))


def _run(cfg, elements, pages=None):
    res, ledger = nz.run_steps(_conv(elements, pages), cfg)
    return res, ledger


def _words_ok(res):
    """Every word box still points at a non-space slice of its element (and of the assembled document)."""
    doc = m.assemble(res)
    for span in doc.page_map.spans:
        page_text = doc.text[span.char_start : span.char_end]
        for s, e, *_ in span.words:
            assert page_text[s:e] and page_text[s:e] == page_text[s:e].strip()
    return doc


def test_running_header_footer_removed_and_printed_page_read(cfg):
    els = []
    for p in range(1, 5):
        els += [
            _el(p, 0, "Ein Service des Musteramts ‒ www.example.test", y=12),
            _el(p, 1, f"Body text on page {p} about § {p} Abs. 1.", y=80),
            _el(p, 2, f"- Seite {p} von 4 -", y=815),
        ]
    res, _ = _run(cfg, els)
    assert [e.text for e in res.elements] == [
        f"Body text on page {p} about § {p} Abs. 1." for p in range(1, 5)
    ]
    assert res.printed_pages == {1: "1", 2: "2", 3: "3", 4: "4"} and res.step_counts["furniture"] == 8
    assert all(e.step == "furniture" and e.src_start == 0 and e.replacement == "" for e in res.edits)


@pytest.mark.parametrize(
    ("footer", "printed"),
    [
        ("Seite 7 von 9", "7"),
        ("Page 7 of 9", "7"),
        ("SYNTHETISCHES BEISPIEL - keine echten Personen - Seite 7", "7"),
        ("- 7 - 1 AZR 1/25", "7"),
        ("7", "7"),
        ("xl", "xl"),
    ],
)
def test_printed_page_patterns(cfg, footer, printed):
    els = [_el(p, 0, "Text " * 5 + str(p), y=300) for p in (1, 2)]
    els += [_el(1, 1, footer, y=815), _el(2, 1, footer, y=815)]
    res, _ = _run(cfg, els)
    assert res.printed_pages[1] == printed and footer not in [e.text for e in res.elements]


def test_x_of_total_needs_the_page_count(cfg):
    els = [_el(p, 0, "Text " * 5, y=300) for p in (1, 2, 3)]
    els += [_el(p, 1, f"L 119/{p + 17}", y=12) for p in (1, 2, 3)] + [
        _el(p, 2, f"{p}/3", y=815) for p in (1, 2, 3)
    ]
    res, _ = _run(cfg, els)
    assert res.printed_pages == {1: "1", 2: "2", 3: "3"}


def test_unique_band_text_and_tables_are_kept(cfg):
    els = [_el(1, 0, "Bürgerliches Gesetzbuch (BGB)", y=40), _el(2, 0, "Anderer Titel", y=40)]
    els += [_el(p, 1, "Kopf | Wert", y=20, kind=m.ElementKind.TABLE) for p in (1, 2)]
    els += [_el(p, 2, "Header", y=10, kind=m.ElementKind.PAGE_HEADER) for p in (1, 2)]
    res, _ = _run(cfg, els)
    assert [e.text for e in res.elements] == [
        "Bürgerliches Gesetzbuch (BGB)",
        "Kopf | Wert",
        "Anderer Titel",
        "Kopf | Wert",
    ]


def test_text_steps(cfg):
    src = "Die\u00a0\u00a0Gebühr  ﬁnden\u200b Pﬂicht e\u0301 ‑‑FA‑‑ Name: ____ Ende\u00ad"
    res, _ledger = _run(cfg, [_el(1, 0, src), _el(1, 1, "lich weiter.")])
    [el] = res.elements
    assert el.text == "Die Gebühr finden Pflicht é --FA-- Name: [___] Endelich weiter."
    for step in ("spaces", "ligatures", "nfc", "nb_hyphen", "blanks", "soft_hyphen"):
        assert res.step_counts[step] >= 1, step
    _words_ok(res)
    lig = next(e for e in res.edits if e.step == "ligatures")
    assert src[lig.src_start : lig.src_end] == "ﬁ" and lig.replacement == "fi"


def test_superscript_satz_markers(cfg):
    els = [
        _el(1, 0, "(34b) ¹ § 34d ist anzuwenden. ² Die Frist gilt."),
        _el(1, 1, "1Ein Leistungsaustausch liegt vor. 2Für die Frage gilt."),
        _el(1, 2, "Fußnote zu Wort¹ bleibt und 3 Kinder bleiben."),
    ]
    res, _ = _run(cfg, els)
    assert [e.text for e in res.elements] == [
        "(34b) ¹§ 34d ist anzuwenden. ²Die Frist gilt.",
        "¹Ein Leistungsaustausch liegt vor. ²Für die Frage gilt.",
        "Fußnote zu Wort¹ bleibt und 3 Kinder bleiben.",
    ]


def test_dehyphenation_joins_lines_and_keeps_word_boxes_aligned(cfg):
    els = [
        _el(1, 0, "Die Verwal-", y=100),
        _el(1, 1, "12", y=110, kind=m.ElementKind.MARGIN),
        _el(1, 2, "tung prüft Ein- und Ausgaben", y=112),
        _el(1, 3, "nach öffentlich-", y=124),
        _el(1, 4, "rechtlichen Regeln; öffentlich-rechtlich ist", y=136),
        _el(1, 5, "Container, Transport-", y=148),
        _el(1, 6, "Fahrzeuge bleiben.", y=160),
    ]
    res, _ = _run(cfg, els)
    texts = [e.text for e in res.elements]
    assert texts == [
        "Die Verwaltung prüft Ein- und Ausgaben",
        "12",
        "nach öffentlich-rechtlichen Regeln; öffentlich-rechtlich ist",
        "Container, Transport-",
        "Fahrzeuge bleiben.",
    ]
    doc = _words_ok(res)
    span = doc.page_map.spans[0]
    page_text = doc.text[span.char_start : span.char_end]
    got = [page_text[s:e] for s, e, *_ in span.words]
    assert got[:3] == ["Die", "Verwal", "tung"]  # the word keeps both boxes (two lines)
    assert "öffentlich-" in got and "rechtlichen" in got
    joined = res.elements[0]
    assert joined.order == 0 and joined.bbox[3] == 122.0  # box spans both lines
    assert (
        sum(e.step == "dehyphenate" for e in res.edits) == 3
    )  # hyphen edit + 2 join entries (2nd keeps "-")


def test_layout_paragraph_dehyphenation(cfg):
    el = _el(1, 0, "Die Verwal- tung und Ein- und Ausgaben sowie Abrech¬ nung", lane=m.Lane.LAYOUT)
    res, _ = _run(cfg, [el])
    assert res.elements[0].text == "Die Verwaltung und Ein- und Ausgaben sowie Abrechnung"
    _words_ok(res)


def test_ledger_offsets_point_into_the_source(cfg):
    src = "A\u00a0\u00a0ﬁx ﬂ ____ x"
    res, _ = _run(cfg, [_el(1, 0, src)])
    assert res.elements[0].text == "A fix fl [___] x"
    for e in res.edits:
        assert 0 <= e.src_start <= e.src_end <= len(src)
    blanks = next(e for e in res.edits if e.step == "blanks")
    assert src[blanks.src_start : blanks.src_end] == "____"


def test_change_share_warns(settings, tmp_path):
    src = m.DocSource(document_id="0" * 8, scope="library", name="x.pdf", sha256="0" * 64, bytes=1)
    ctx = m.DocContext(
        source=src, pdf=b"", pdf_path=tmp_path / "x", workdir=tmp_path, settings=settings, job="t"
    )
    conv = _conv([_el(1, 0, "ﬁ" * 50 + " text")])
    rec = StageTimer(3, "normalise")
    res = nz.normalise(ctx, rec, conv)
    assert rec.status.value == "warn" and rec.notes == ["normalise_change_share:ligatures"]
    d = m.NormaliseDetail.model_validate(rec.detail)
    assert d.over_limit == ["ligatures"] and d.change_share["ligatures"] > 0.5 and d.samples["ligatures"]
    assert res.elements[0].text.startswith("fifi") and "ﬁ" not in repr((rec.input, rec.output, rec.notes))


def test_deterministic(cfg):
    els = [
        _el(p, i, f"Zeile {i} Verwal-" if i % 2 == 0 else "tung bleibt", y=100 + 12 * i)
        for p in (1, 2)
        for i in range(6)
    ]
    a, _ = _run(cfg, els)
    b, _ = _run(cfg, els)
    assert a.model_dump_json() == b.model_dump_json()


def test_broken_ti_glyph_and_letterhead_superscripts(cfg):
    els = [
        _el(1, 0, "Die PosiƟon im commiƩee wird sorgfälƟg seƫngs geprüft."),
        _el(1, 1, "HAUSANSCHRIFT Wilhelmstraße ⁹⁷ TEL 030"),
        _el(1, 2, "Erster Satz gilt. ² Zweiter Satz gilt."),
    ]
    res, _ = _run(cfg, els)
    assert res.elements[0].text == "Die Position im committee wird sorgfältig settings geprüft."
    assert res.elements[1].text == "HAUSANSCHRIFT Wilhelmstraße ⁹⁷ TEL 030"  # not glued to "TEL"
    assert res.elements[2].text == "Erster Satz gilt. ²Zweiter Satz gilt."
    _words_ok(res)
