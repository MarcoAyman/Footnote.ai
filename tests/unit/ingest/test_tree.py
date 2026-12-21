"""P2-B tree (I4): statutes (DE, EN, EU), decisions, guidance, contracts, generic, on synthetic normalised text."""

from footnote.ingest import model as m
from footnote.ingest import tree as tr
from footnote.settings import get_settings

N = m.NodeKind


def norm(pages, lane=m.Lane.TEXT, printed=None):
    """NormaliseResult from pages of lines: a str, or (text, kind, bold[, size[, bbox]])."""
    els = []
    for p, lines in enumerate(pages, start=1):
        for o, item in enumerate(lines):
            text, kind, bold, size, box = (
                item,
                m.ElementKind.TEXT,
                False,
                10.0,
                (50.0, 100.0 + 12 * o, 540.0, 110.0),
            )
            if isinstance(item, tuple):
                text, kind, bold = item[0], item[1], item[2]
                size = item[3] if len(item) > 3 else size
                box = item[4] if len(item) > 4 else box
            els.append(
                m.Element(page=p, order=o, kind=kind, text=text, bbox=box, lane=lane, bold=bold, size=size)
            )
    geoms = [m.PageGeom(page=p, width=595.0, height=842.0, lane=lane) for p in range(1, len(pages) + 1)]
    pp = printed or {p: str(p) for p in range(1, len(pages) + 1)}
    return m.NormaliseResult(pages=geoms, elements=els, printed_pages=pp)


def parse(n, family, language="de", key=None, title=None):
    return tr.parse(n, family=family, language=language, title=title, doc_key=key, settings=get_settings())


STATUTE = [
    [
        "Mietgesetz (MietG)",
        "MietG",
        "Ausfertigungsdatum: 01.01.2000",
        "Stand: zuletzt geändert durch Art. 2 G v. 23.7.2026 I Nr. 226",
        "Inhaltsübersicht",
        "Abschnitt 1",
        "Allgemeines",
        "§ 1 Anwendungsbereich",
        "§ 2 Fristen",
        "§§ 3 bis 4 (weggefallen)",
    ],
    [
        "Abschnitt 1",
        "Allgemeines",
        "§ 1 Anwendungsbereich",
        "Dieses Gesetz gilt für alle Mietverhältnisse über Wohnraum, soweit nichts anderes bestimmt ist.",
        "§ 2 Fristen",
        "(1) Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des Monats zulässig.",
        "(2) Die Frist verlängert sich nach § 573 Abs. 3 BGB für den Vermieter, wenn der Vertrag lange bestand:",
        "1.",
        "nach fünf Jahren um drei Monate,",
        "2.",
        "nach acht Jahren um sechs Monate.",
        "(3) Eine abweichende Vereinbarung ist unwirksam.",
        "Fußnote",
        "(+++ § 2: Zur Anwendung vgl. § 5 Abs. 3 Satz 1 +++)",
    ],
    [
        "§§ 3 bis 4 (weggefallen)",
        "Anlage 1 (zu § 2)",
        "§ 1 Muster",
        "Das Muster der Kündigung ist dieser Anlage beigefügt und von beiden Seiten zu unterschreiben.",
    ],
]


def test_statute_outline_toc_preamble_and_offsets():
    t = parse(norm(STATUTE), m.Family.F1)
    kinds = [n.kind for n in t.nodes]
    assert t.nodes[0].label == "MietG" and t.numbered
    assert kinds.count(N.TOC) == 1 and kinds.count(N.PREAMBLE) == 1
    secs = [(n.label, n.namespace, n.page_start) for n in t.nodes if n.kind is N.SECTION]
    assert secs == [("§ 1", "main", 2), ("§ 2", "main", 2), ("§§ 3 bis 4", "main", 3), ("§ 1", "anlage-1", 3)]
    s2 = next(n for n in t.nodes if n.kind is N.SECTION and n.number == "2")
    paras = [n for n in t.nodes if n.parent == s2.idx and n.kind is N.PARA]
    assert [p.number for p in paras] == ["1", "2", "3"]
    assert [n.label for n in t.nodes if n.kind is N.NUMBER] == ["1.", "2."]
    ed = [n for n in t.nodes if n.kind is N.EDITORIAL]
    assert len(ed) == 2 and "+++" in t.doc.text[ed[0].char_start : ed[0].char_end]
    assert "(weggefallen)" in t.doc.text[ed[1].char_start : ed[1].char_end]
    for n in t.nodes:  # every node is a slice of the one document text, children inside parents
        assert 0 <= n.char_start <= n.char_end <= len(t.doc.text)
        if n.parent is not None:
            p = t.nodes[n.parent]
            assert p.char_start <= n.char_start and n.char_end <= p.char_end
    assert [n.idx for n in t.nodes] == list(range(len(t.nodes)))


def test_block_never_swallows_a_section():
    pages = [
        [
            "Abschnitt 2",
            "Allgemeine Geschäftsbedingungen",
            "*) Amtlicher Hinweis: Dieser Abschnitt dient der Umsetzung einer Richtlinie.",
            "§ 5 Einbeziehung",
            "(1) Allgemeine Geschäftsbedingungen sind alle vorformulierten Vertragsbedingungen für viele Verträge.",
            "§ 6 Vorrang",
            "Individuelle Vertragsabreden haben Vorrang vor Allgemeinen Geschäftsbedingungen in jedem Fall.",
        ]
    ]
    t = parse(norm(pages), m.Family.F1)
    for n in t.nodes:
        if n.kind is N.SECTION:
            assert t.nodes[n.parent].kind is N.DIVISION


def test_estg_superscript_satz_markers_become_sentences():
    # A04-like page built in-test (P10: normalise glues superscript Satz numbers to the sentence start)
    pages = [
        [
            "§ 1 Steuerpflicht",
            (
                "(1) ¹Natürliche Personen, die im Inland einen Wohnsitz haben, sind unbeschränkt steuerpflichtig. "
                "²Zum Inland gehört auch der Festlandsockel. ³Dies gilt nur, soweit dort Rohstoffe gewonnen werden."
            ),
            "(2) ¹Unbeschränkt steuerpflichtig sind auch deutsche Staatsangehörige im Ausland.",
        ]
    ]
    t = parse(norm(pages), m.Family.F1)
    sats = [n for n in t.nodes if n.kind is N.SENTENCE]
    assert [s.number for s in sats] == ["1", "2", "3"]
    assert t.doc.text[sats[1].char_start :].startswith("²Zum Inland")
    assert all(t.nodes[s.parent].kind is N.PARA for s in sats)


def test_english_sections_take_the_title_line():
    pages = [
        [
            "Section 573c",
            "Notice periods for ordinary termination",
            "(1) Notice of termination is permissible at the latest on the third working day of a calendar month.",
            "(2) In the case of residential space let for temporary use only, a shorter notice period may be agreed.",
            "Section 574",
            "Objection by the lessee to termination",
            "(1) The lessee may object to the termination and demand continuation of the lease from the lessor.",
        ]
    ]
    t = parse(norm(pages), m.Family.F1, language="en")
    secs = [(n.label, n.title) for n in t.nodes if n.kind is N.SECTION]
    assert secs == [
        ("Section 573c", "Notice periods for ordinary termination"),
        ("Section 574", "Objection by the lessee to termination"),
    ]


DECISION = [
    [
        "BUNDESFINANZHOF Urteil vom 12. März 2026, IX R 3/25",
        "Leitsatz",
        "Werbungskosten bei einer Ferienwohnung sind nur bei Vermietungsabsicht abziehbar.",
        "Tenor",
        "Die Revision wird als unbegründet zurückgewiesen.",
        "Gründe",
        "I.",
        "1",
        "Die Kläger vermieteten im Streitjahr eine Ferienwohnung an wechselnde Gäste über eine Agentur.",
        "2",
        "Das Finanzamt erkannte die Werbungskosten nicht an, weil die Vermietungsabsicht fehlte.",
        "3 Die Revision ist unbegründet, weil das Finanzgericht die Absicht zu Recht verneint hat.",
    ]
]


def test_decision_parts_and_margin_numbers():
    t = parse(norm(DECISION), m.Family.F3)
    parts = [n.title for n in t.nodes if n.kind is N.PART]
    assert parts == ["Leitsatz", "Tenor", "Gründe"]
    rns = [n for n in t.nodes if n.kind is N.RN]
    assert [r.number for r in rns] == ["1", "2", "3"]
    assert all(t.nodes[r.parent].kind is N.PART for r in rns)
    assert t.nodes[0].label == ""  # decisions hold no law


CONTRACT = [
    [
        "MIETVERTRAG zwischen Vermieterin und Mieter über eine Wohnung",
        "§ 1 Mietsache",
        "(1) Vermietet wird die Wohnung im zweiten Obergeschoss links mit drei Zimmern.",
        "(2) Die Wohnung wird zu Wohnzwecken vermietet.",
    ],
    [
        "§ 4 Kündigung",
        "§ 4 Abs. 1: Der Mieter kann das Mietverhältnis nur mit einer Kündigungsfrist von sechs Monaten kündigen.",
        "§ 4 Abs. 2: Die Kündigung bedarf der Schriftform.",
    ],
]


def test_contract_clauses_and_inline_subclauses():
    t = parse(norm(CONTRACT), m.Family.F9)
    cl = [(n.label, n.number, t.nodes[n.parent].kind) for n in t.nodes if n.kind is N.CLAUSE]
    assert cl == [
        ("§ 1", "1", N.DOCUMENT),
        ("(1)", "1", N.CLAUSE),
        ("(2)", "2", N.CLAUSE),
        ("§ 4", "4", N.DOCUMENT),
        ("§ 4 Abs. 1:", "1", N.CLAUSE),
        ("§ 4 Abs. 2:", "2", N.CLAUSE),
    ]


def test_generic_tree_by_font_and_tables_without_numbering():
    h = m.ElementKind.HEADING
    pages = [
        [
            ("Ratgeber Nebenkosten", h, True, 18.0),
            "Dieser Ratgeber erklärt, welche Nebenkosten auf Mieter umgelegt werden dürfen und welche nicht.",
            ("Umlagefähige Kosten", m.ElementKind.TEXT, True, 12.0),
            "Grundsteuer, Wasser und Müllabfuhr sind umlagefähig, wenn der Vertrag es vorsieht.",
            ("Kostenart | Umlagefähig\nGrundsteuer | ja\nVerwaltung | nein", m.ElementKind.TABLE, False),
        ]
    ]
    t = parse(norm(pages), m.Family.F11)
    kinds = [n.kind for n in t.nodes]
    assert not t.numbered and kinds.count(N.HEADING) == 2 and kinds.count(N.TABLE) == 1


def test_build_tree_stage_records_counts_only():
    from footnote.runs.stage import StageTimer

    n = norm(CONTRACT)
    ctx = m.DocContext(
        source=m.DocSource(document_id="x", scope="session", name="x.pdf", sha256="0", bytes=1),
        pdf=b"",
        pdf_path=__import__("pathlib").Path("/nonexistent.pdf"),
        workdir=__import__("pathlib").Path("."),
        settings=get_settings(),
        job="t",
    )
    rec = StageTimer(4, "tree")
    t = tr.build_tree(ctx, rec, n)
    assert t.family is m.Family.F9  # detected for an upload
    assert set(rec.output) == {"nodes", "sections", "chars", "numbered"}
    assert all(isinstance(v, int | bool) for v in rec.output.values())
