"""P2-B chunk (I5): slice invariant per family, ordinals, anchors, splitting, parents, coverage, determinism."""

import importlib.util
from pathlib import Path

import pytest

from footnote.ingest import chunk as ck
from footnote.ingest import model as m
from footnote.settings import get_settings

_spec = importlib.util.spec_from_file_location("p2b_tree_fixtures", Path(__file__).with_name("test_tree.py"))
T = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(T)  # type: ignore[union-attr]

S = get_settings()
EU = [
    [
        "Verordnung (EU) 2026/1 über Mietdaten (MietDVO)",
        "in Erwägung nachstehender Gründe:",
        "(1) Die Union sollte einheitliche Regeln für Mietdaten schaffen, damit Mieter geschützt werden.",
        "(2) Die Mitgliedstaaten sollten die Regeln bis zum Jahr 2028 vollständig umsetzen.",
        "HABEN FOLGENDE VERORDNUNG ERLASSEN:",
        "Artikel 1",
        "Gegenstand",
        "(1) Diese Verordnung regelt die Verarbeitung von Mietdaten in der gesamten Union.",
        "(2) Sie gilt nicht für Daten, die ausschließlich privat genutzt werden.",
        "Artikel 2",
        "Begriffe",
        "Im Sinne dieser Verordnung bezeichnet Mietdaten alle Angaben über ein Mietverhältnis.",
    ]
]
GUIDANCE = [
    [
        "BMF-Schreiben vom 1. Februar 2026 zur Ferienwohnung",
        "1",
        "Einkünfte aus der Vermietung einer Ferienwohnung sind Einkünfte aus Vermietung und Verpachtung.",
        "2",
        "Die Vermietungsabsicht ist bei einer ausschließlichen Vermietung ohne Weiteres zu unterstellen.",
        "3",
        "Bei teilweiser Selbstnutzung ist die Absicht anhand einer Prognose der Überschüsse zu prüfen.",
    ]
]
GENERIC = [
    [
        ("Ratgeber Nebenkosten", m.ElementKind.HEADING, True, 18.0),
        " ".join(["Mieter zahlen Nebenkosten nur nach Vertrag und Abrechnung."] * 80),
        ("Kostenart | Umlagefähig\nGrundsteuer | ja\nVerwaltung | nein", m.ElementKind.TABLE, False),
    ]
]
FIXTURES = {
    m.Family.F1: (T.STATUTE, "de"),
    m.Family.F2: (EU, "de"),
    m.Family.F3: (T.DECISION, "de"),
    m.Family.F4: (GUIDANCE, "de"),
    **{f: (GENERIC, "de") for f in (m.Family.F5, m.Family.F6, m.Family.F7, m.Family.F8, m.Family.F11)},
    m.Family.F9: (T.CONTRACT, "de"),
    m.Family.F10: (T.CONTRACT, "de"),
    m.Family.F12: (GENERIC, "de"),
}


def chunks_of(family, pages=None, language="de"):
    pages = pages or FIXTURES[family][0]
    tree = T.parse(T.norm(pages), family, language=language)
    mode = "law" if ck.chunker_for(tree) is m.Chunker.LAW else "generic"
    return tree, ck.build_chunks(tree, S, mode)


@pytest.mark.parametrize("family", list(m.Family))
def test_slice_invariant_and_contiguous_ordinals(family):
    tree, chunks = chunks_of(family)
    assert chunks
    assert all(c.text == tree.doc.text[c.char_start : c.char_end] for c in chunks)
    assert [c.ordinal for c in chunks] == list(range(len(chunks)))
    by_ord = {c.ordinal: c for c in chunks}
    for c in chunks:
        if c.level == "leaf":
            p = by_ord[c.parent_ordinal]
            assert p.level == "parent" and p.ordinal < c.ordinal
            assert p.char_start <= c.char_start and c.char_end <= p.char_end
            assert c.tokens <= S.chunking.leaf_hard_max_tokens
        else:
            assert c.parent_ordinal is None and c.tokens <= S.chunking.parent_cap_tokens
        assert c.flags == sorted(set(c.flags))
    assert ck.coverage(tree, chunks).gap_share <= S.ingest.coverage_gap_warn


def test_statute_anchors_trail_editorial_and_anlage():
    _, chunks = chunks_of(m.Family.F1)
    leaves = [c for c in chunks if c.level == "leaf"]
    a1 = next(
        c for c in leaves if c.anchors.section == "2" and c.anchors.para == "1" and "anlage" not in c.flags
    )
    assert a1.text.startswith("Die Kündigung ist spätestens")
    assert a1.anchors.law == "MietG" and a1.anchors.label == "§ 2 Abs. 1 MietG"
    assert (
        a1.trail == ["MietG", "Abschnitt 1 Allgemeines", "§ 2", "Abs. 1"] and a1.kind is m.ChunkKind.LAW_PARA
    )
    a2 = next(c for c in leaves if c.anchors.section == "2" and c.anchors.para == "2")
    assert "nach acht Jahren" in a2.text  # Nr. items stay inside their Abs.
    ed = [c for c in leaves if "editorial" in c.flags]
    assert any("+++ § 2" in c.text for c in ed) and all(c.anchors.para is None for c in ed)
    assert not any("+++" in c.text for c in leaves if c.anchors.para == "3")
    stub = next(c for c in leaves if c.anchors.section == "3")
    assert "editorial" in stub.flags and stub.text == "(weggefallen)"
    anl = next(c for c in leaves if "anlage" in c.flags and c.anchors.section == "1")
    assert anl.anchors.label == "Anlage 1 § 1 MietG"
    whole = next(c for c in leaves if c.anchors.section == "1" and "anlage" not in c.flags)
    assert whole.kind is m.ChunkKind.LAW_SECTION and whole.text.startswith("Dieses Gesetz gilt")
    parent = next(c for c in chunks if c.ordinal == a1.parent_ordinal)
    assert parent.kind is m.ChunkKind.LAW_SECTION and parent.text.startswith("§ 2 Fristen")
    assert parent.anchors.label == "§ 2 MietG"
    toc = [c for c in leaves if "toc" in c.flags]
    assert toc and all(c.anchors.section is None for c in toc)


def test_decision_rn_anchors_without_law():
    _, chunks = chunks_of(m.Family.F3)
    rn = [c for c in chunks if c.level == "leaf" and c.anchors.rn]
    assert [(c.anchors.rn, c.anchors.label) for c in rn] == [("1", "Rn. 1"), ("2", "Rn. 2"), ("3", "Rn. 3")]
    assert rn[2].text.startswith("Die Revision ist unbegründet")  # leading number stripped
    assert all(c.anchors.law is None and c.kind is m.ChunkKind.RN for c in rn)
    parent = next(c for c in chunks if c.ordinal == rn[0].parent_ordinal)
    assert parent.kind is m.ChunkKind.DECISION_PART


def test_guidance_margin_numbers_and_eu_recitals():
    _, chunks = chunks_of(m.Family.F4)
    rz = [c for c in chunks if c.level == "leaf" and c.anchors.rn]
    assert [c.anchors.label for c in rz] == ["Rz. 1", "Rz. 2", "Rz. 3"]
    assert all(c.kind is m.ChunkKind.MARGIN_PARA for c in rz)
    _, eu = chunks_of(m.Family.F2)
    art = next(c for c in eu if c.level == "leaf" and c.anchors.section == "1" and c.anchors.para == "2")
    assert art.anchors.label.startswith("Art. 1 Abs. 2")
    rec = [
        c
        for c in eu
        if c.level == "leaf" and c.anchors.label and c.anchors.label.startswith("Erwägungsgrund")
    ]
    assert len(rec) == 2


def test_contract_clause_anchors_have_no_law():
    _, chunks = chunks_of(m.Family.F9)
    c = next(x for x in chunks if x.level == "leaf" and x.anchors.section == "4" and x.anchors.para == "1")
    assert c.text.startswith("Der Mieter kann das Mietverhältnis") and c.anchors.law is None
    assert c.kind is m.ChunkKind.CLAUSE and c.anchors.label == "§ 4 Abs. 1"


def test_generic_windows_overlap_and_tables_are_row_groups():
    _, chunks = chunks_of(m.Family.F11)
    prose = [c for c in chunks if c.level == "leaf" and c.kind is m.ChunkKind.PROSE]
    assert len(prose) >= 2 and all(len(c.text.split()) <= S.chunking.generic_words for c in prose)
    assert prose[1].char_start < prose[0].char_end  # 50-word overlap
    tab = [c for c in chunks if c.level == "leaf" and c.kind is m.ChunkKind.TABLE_ROWS]
    assert tab and "table" in tab[0].flags and tab[0].text.startswith("Kostenart | Umlagefähig")


def test_long_abs_is_split_at_satz_markers():
    sentence = (
        "Die steuerpflichtige Person hat alle Einkünfte aus dem In- und Ausland vollständig zu erklären"
    )
    long_abs = "(1) " + " ".join(
        f"{''.join('⁰¹²³⁴⁵⁶⁷⁸⁹'[int(ch)] for ch in str(i))}{sentence} in Fall {i}." for i in range(1, 41)
    )
    pages = [["§ 2 Einkünfte", long_abs]]
    _tree, chunks = chunks_of(m.Family.F1, pages)
    parts = [c for c in chunks if c.level == "leaf" and c.anchors.section == "2"]
    assert len(parts) >= 2 and all("split" in c.flags for c in parts)
    assert parts[0].anchors.sentence == "1" and parts[1].anchors.sentence not in (None, "1")
    assert all(c.tokens <= S.chunking.leaf_split_tokens for c in parts)
    assert parts[1].text.startswith("⁰¹²³⁴⁵⁶⁷⁸⁹"[int(parts[1].anchors.sentence[0])])
    parents = {c.parent_ordinal for c in parts}
    assert all(
        next(x for x in chunks if x.ordinal == p).tokens <= S.chunking.parent_cap_tokens for p in parents
    )


def test_header_plus_hard_max_stays_under_the_budget():
    _, chunks = chunks_of(m.Family.F1)
    longest = max(chunks, key=lambda c: len(c.header()))
    # the longest real trail (BGB: 6 divisions + § + Abs.) is far below this; assert the budget with margin
    trail = ["BGB"] + ["Unterkapitel 2 Mietverhältnisse auf unbestimmte Zeit und ihre Beendigung"[:60]] * 8
    hdr = m.TRAIL_SEP.join([*trail, "§ 573c", "Abs. 1"])
    from footnote.ingest.tokens import count_tokens

    budget = S.chunking.header_plus_leaf_max_tokens
    assert count_tokens(hdr) + S.chunking.leaf_hard_max_tokens < budget
    assert count_tokens(longest.header()) + S.chunking.leaf_hard_max_tokens < budget


def test_deterministic_output():
    a = [c.model_dump() for c in chunks_of(m.Family.F1)[1]]
    b = [c.model_dump() for c in chunks_of(m.Family.F1)[1]]
    assert a == b


def test_coverage_counts_a_lost_body_line_as_gap():
    tree, chunks = chunks_of(m.Family.F1)
    leaves = [c for c in chunks if c.level == "leaf"]
    drop = max(leaves, key=lambda c: c.char_end - c.char_start)
    audit = ck.coverage(tree, [c for c in chunks if c is not drop])
    assert audit.gap_share > 0 and audit.gaps and audit.excluded["toc"] > 0


def test_stage_fails_on_a_leaf_over_the_hard_max(monkeypatch):
    from footnote.runs.stage import StageTimer

    tree, _ = chunks_of(m.Family.F1)
    monkeypatch.setattr(ck, "count_tokens_many", lambda texts, s=None: [5000] * len(texts))
    monkeypatch.setattr(ck, "count_tokens", lambda text, s=None: 5000)
    ctx = m.DocContext(
        source=m.DocSource(document_id="x", scope="library", name="x.pdf", sha256="0", bytes=1),
        pdf=b"",
        pdf_path=Path("/nonexistent.pdf"),
        workdir=Path("."),
        settings=S,
        job="t",
    )
    with pytest.raises(m.IngestFailure) as e:
        ck.chunk(ctx, StageTimer(5, "chunk"), tree)
    assert e.value.code is m.IngestError.LEAF_OVER_MAX


def test_generic_headings_are_inside_leaves():
    h = m.ElementKind.HEADING
    pages = [
        [(f"Feld {i} Angaben zur Person", h, True, 12.0) for i in range(1, 30)] + ["Ende des Formulars."]
    ]
    tree, chunks = chunks_of(m.Family.F5, pages)
    audit = ck.coverage(tree, chunks)
    assert audit.excluded["labels"] == 0 and audit.gap_share == 0.0
    assert any(c.level == "leaf" and c.text.startswith("Feld 1 Angaben") for c in chunks)
