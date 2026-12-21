"""parse_anchors table (P4-A acceptance 1) and the lexicon loader."""

from __future__ import annotations

from pathlib import Path

import pytest

from footnote.retrieve.anchors import Lexicon, _build_lexicon, load_lexicon, parse_anchors

LEXICON = Path(__file__).resolve().parents[3] / "config" / "lexicon.yaml"


@pytest.fixture(scope="module")
def lex() -> Lexicon:
    return _build_lexicon(LEXICON.read_bytes())


def test_load_lexicon_is_cached_per_mtime(settings, lex):
    a = load_lexicon(settings)
    assert a is load_lexicon(settings)
    assert a.sha256 == lex.sha256 and a.by_upper["STGB"] == "StGB"
    assert a.aliases["german civil code"] == "BGB"


def laws(q: str, lex: Lexicon) -> list[tuple[str, str, bool]]:
    return [(m.abbr, m.via, m.after_trigger) for m in parse_anchors(q, lex).laws]


def refs(q: str, lex: Lexicon) -> list[tuple]:
    return [(a.kind, a.law, a.section, a.para, a.sentence, a.label) for a in parse_anchors(q, lex).anchors]


# (query, expected laws [(abbr, via, after_trigger)], expected anchors [(kind, law, section, para, sentence, label)])
CASES = [
    (
        "§ 573c Abs. 1 Satz 2 BGB",
        [("BGB", "abbr", True)],
        [("section", "BGB", "573c", "1", "2", "§ 573c Abs. 1 Satz 2 BGB")],
    ),
    (
        "§§ 535, 536 BGB",
        [("BGB", "abbr", True)],
        [
            ("section", "BGB", "535", None, None, "§ 535 BGB"),
            ("section", "BGB", "536", None, None, "§ 536 BGB"),
        ],
    ),
    (
        "Art. 6 Abs. 1 lit. f DSGVO",
        [("DSGVO", "abbr", True)],
        [("article", "DSGVO", "6", "1", None, "Art. 6 Abs. 1 lit. f DSGVO")],
    ),
    (
        "Section 573c (1) Civil Code",
        [("BGB", "alias", True)],
        [("section", "BGB", "573c", "1", None, "Section 573c (1) BGB")],
    ),
    ("§ 1 stgb", [("StGB", "abbr", True)], [("section", "StGB", "1", None, None, "§ 1 StGB")]),
    ("§ 573c BGB", [("BGB", "abbr", True)], [("section", "BGB", "573c", None, None, "§ 573c BGB")]),
    ("Gilt § 573C bgb?", [("BGB", "abbr", True)], [("section", "BGB", "573c", None, None, "§ 573c BGB")]),
    ("§573c BGB", [("BGB", "abbr", True)], [("section", "BGB", "573c", None, None, "§ 573c BGB")]),
    ("Artikel 3 GG", [("GG", "abbr", True)], [("article", "GG", "3", None, None, "Art. 3 GG")]),
    (
        "Art. 6(1)(f) GDPR",
        [("DSGVO", "alias", True)],
        [("article", "DSGVO", "6", "1", None, "Art. 6 Abs. 1 lit. f DSGVO")],
    ),
    (
        "Sec. 15 VAT Act",
        [("UStG", "alias", True)],
        [("section", "UStG", "15", None, None, "Section 15 UStG")],
    ),
    (
        "Sections 1 and 2 of the Fiscal Code",
        [("AO", "alias", True)],
        [
            ("section", "AO", "1", None, None, "Section 1 AO"),
            ("section", "AO", "2", None, None, "Section 2 AO"),
        ],
    ),
    (
        "§ 14 Abs. 4 Nr. 1 UStG",
        [("UStG", "abbr", True)],
        [("section", "UStG", "14", "4", None, "§ 14 Abs. 4 Nr. 1 UStG")],
    ),
    ("§ 535 BGB.", [("BGB", "abbr", True)], [("section", "BGB", "535", None, None, "§ 535 BGB")]),
    (
        "§ 15 des Umsatzsteuergesetzes",
        [("UStG", "alias", True)],
        [("section", "UStG", "15", None, None, "§ 15 UStG")],
    ),
    ("Was regelt § 573c?", [], [("section", None, "573c", None, None, "§ 573c")]),
    ("Strafgesetzbuch", [("StGB", "alias", False)], []),
    ("German Civil Code", [("BGB", "alias", False)], []),
    ("VAT Act", [("UStG", "alias", False)], []),
    ("Was sagt das UStG zu Gutschriften?", [("UStG", "abbr", False)], []),
    ("Gilt die DSGVO auch hier?", [("DSGVO", "abbr", False)], []),
    (
        "§ 15 UStG und § 1 StGB",
        [("UStG", "abbr", True), ("StGB", "abbr", True)],
        [
            ("section", "UStG", "15", None, None, "§ 15 UStG"),
            ("section", "StGB", "1", None, None, "§ 1 StGB"),
        ],
    ),
    # false positives: authorities, courts, company forms, banking words, a sentence-initial capitalised word
    ("Das BMF hat entschieden", [], []),
    ("Laut BFH und BGH gilt das", [], []),
    ("Der EuGH hat geurteilt", [], []),
    ("Die GmbH und die AG zahlen", [], []),
    ("IBAN und 500 EUR", [], []),
    ("Miete ist zum Monatsende fällig", [], []),
    ("Das LAG Köln hat entschieden", [], []),
    ("gmbh stgb bgb in Kleinbuchstaben", [], []),
]


@pytest.mark.parametrize(("query", "want_laws", "want_refs"), CASES, ids=[c[0] for c in CASES])
def test_parse_table(query, want_laws, want_refs, lex):
    assert laws(query, lex) == want_laws
    assert refs(query, lex) == want_refs


def test_rn_and_case_numbers(lex):
    a = parse_anchors("Rn. 23", lex).anchors
    assert [(x.kind, x.rn, x.label) for x in a] == [("rn", "23", "Rn. 23")]
    a = parse_anchors("Az. IX ZR 123/22", lex).anchors
    assert [(x.kind, x.az, x.label) for x in a] == [("az", "IX ZR 123/22", "Az. IX ZR 123/22")]
    a = parse_anchors("Urteil V R 7/21, Rz. 15", lex).anchors
    assert [(x.kind, x.az or x.rn) for x in a] == [("az", "V R 7/21"), ("rn", "15")]
    a = parse_anchors("BVerfG 1 BvR 12/20 und EuGH C-311/18", lex).anchors
    assert [x.az for x in a] == ["1 BvR 12/20", "C-311/18"]
    assert parse_anchors("Az.  IX  ZR 123/22", lex).anchors[0].az == "IX ZR 123/22"  # whitespace collapsed
    assert parse_anchors("IX ZR 123/22", lex).laws == []  # the register "ZR" is no law


def test_offsets_point_into_the_query(lex):
    q = "Kann ich nach § 573c Abs. 1 BGB kündigen? Siehe auch Strafgesetzbuch."
    out = parse_anchors(q, lex)
    assert q[out.anchors[0].start : out.anchors[0].end] == "§ 573c Abs. 1"
    assert [q[m.start : m.end] for m in out.laws] == ["BGB", "Strafgesetzbuch"]
    assert [m.surface for m in out.laws] == ["BGB", "Strafgesetzbuch"]
    starts = [m.start for m in out.laws]
    assert starts == sorted(starts)


def test_deterministic(lex):
    q = "§§ 535, 536 BGB, Art. 6 DSGVO, VAT Act, Rn. 4, IX ZR 1/22"
    assert parse_anchors(q, lex).model_dump_json() == parse_anchors(q, lex).model_dump_json()


def test_trigger_only_and_alias_conflicts():
    raw = (
        'laws:\n  "G 10": {title: x, src: gii}\n  "UmwStG": {title: x, aliases: ["Umwandlungssteuergesetz"]}\n'
        '  "UmwStG 2006": {title: x, aliases: ["Umwandlungssteuergesetz"]}\n  "Maß": {title: y, aliases: ["Maßgesetz"]}\n'
        'trigger_only: ["G 10"]\n'
    ).encode()
    lex = _build_lexicon(raw)
    assert lex.aliases["umwandlungssteuergesetz"] == "UmwStG"  # shortest key wins, every load
    assert parse_anchors("G 10 gilt", lex).laws == []  # trigger-only standalone
    assert [m.abbr for m in parse_anchors("§ 3 G 10", lex).laws] == ["G 10"]
    assert [m.abbr for m in parse_anchors("das Maßgesetz", lex).laws] == ["Maß"]  # ß survives casefold
    assert len(lex.sha256) == 64
