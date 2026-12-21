"""Q8 verify: normalisation map, verbatim check, cut codes, offsets and pages, line merging."""

from __future__ import annotations

import pytest

from footnote.answer import verify as V
from footnote.retrieve.model import AnswerCitation, AnswerSentence, ModelAnswer, QueryCode


def answer(*cites: tuple[int, str, str], sentences=None) -> ModelAnswer:
    cs = [AnswerCitation(n=n, source=src, quote=q) for n, src, q in cites]
    ss = sentences or [AnswerSentence(text=f"Satz {c.n}.", cites=[c.n]) for c in cs]
    return ModelAnswer(status="answered", language="de", sentences=ss, citations=cs)


@pytest.mark.parametrize(
    ("raw", "norm"),
    [
        (
            "(1) ¹Die Frist beträgt drei Monate. ²Sie verlängert sich.",
            "(1) Die Frist beträgt drei Monate. Sie verlängert sich.",
        ),
        ("Kündi\u00adgungs\u00adfrist", "Kündigungsfrist"),
        ("Kündi\u00ad\ngung", "Kündigung"),
        ("drei\u00a0Monate\u202fspäter", "drei Monate später"),
        ("„Mieter“ und ‚Vermieter‘ – auch »Dritte«", '"Mieter" und \'Vermieter\' - auch "Dritte"'),
        ("  Ende\nder Zeile\f\fneue  Seite\t ", "Ende der Zeile neue Seite"),
        ("Gebu\u0308hr", "Gebühr"),  # decomposed umlaut -> NFC
        ("A\u200bB", "AB"),
        ("Groß und klein", "Groß und klein"),  # case kept
    ],
)
def test_normalise(raw, norm):
    out, starts = V.normalise(raw)
    assert out == norm and len(starts) == len(out) and starts == sorted(starts)


def test_normalise_map_points_into_source():
    raw = "a\u00a0\n ²b\u00adc „d“"
    out, starts = V.normalise(raw)
    assert out == 'a bc "d"'
    assert [raw[i] for i in starts] == ["a", "\u00a0", "b", "c", " ", "„", "d", "“"]


LEAF_TEXT = (
    "(1) ¹Der Mieter kann das Mietverhältnis mit einer Frist von drei Monaten kün\u00addigen. ²Die Frist\u00a0verlängert "
    "sich nicht.\n(2) Die Kaution beträgt drei Monats-\fmieten und ist auf einem getrennten Konto anzulegen."
)


def _lease(passage, **kw):
    return passage("S1", LEAF_TEXT, char_start=1000, page_start=3, ordinal=12, **kw)


def test_verbatim_despite_superscripts_shy_nbsp_and_breaks(passage):
    p = _lease(passage)
    quote = "Der Mieter kann das Mietverhältnis mit einer Frist von drei Monaten kündigen. Die Frist verlängert sich"
    checks, sentences = V.verify(answer((1, "S1", quote)), [p], min_quote_words=6, leaf_texts={})
    [c] = checks
    assert c.code is None and c.verbatim and c.found and c.chunk_id == p.chunk_id
    doc = " " * p.char_start + p.text  # document text with the passage at its offsets
    assert V.normalise(doc[c.char_start : c.char_end])[0] == quote
    assert (c.page, c.page_end) == (3, 3) and sentences[0].backed


def test_offsets_and_pages_across_a_page_break(passage):
    p = _lease(passage)
    quote = "Die Kaution beträgt drei Monats- mieten und ist auf einem getrennten Konto"
    [c], _ = V.verify(answer((1, "S1", quote)), [p], min_quote_words=6, leaf_texts={})
    assert c.code is None and (c.page, c.page_end) == (3, 4)
    doc = " " * p.char_start + p.text
    assert "\f" in doc[c.char_start : c.char_end]
    assert V.normalise(doc[c.char_start : c.char_end])[0] == quote
    later = "und ist auf einem getrennten Konto anzulegen."
    [c2], _ = V.verify(answer((1, "S1", later)), [p], min_quote_words=6, leaf_texts={})
    assert (c2.page, c2.page_end) == (4, 4)


def test_cuts_not_verbatim_source_missing_too_short(passage):
    p = _lease(passage)
    ans = answer(
        (1, "S1", "Der Mieter darf das Mietverhältnis mit drei Monaten Frist kündigen."),  # reworded
        (2, "S9", "Der Mieter kann das Mietverhältnis mit einer Frist"),  # unknown label
        (3, "S1", "Die Frist verlängert sich nicht."),  # 5 words
        (4, "S1", "„Die Kaution beträgt drei Monats- mieten“"),  # wrapped in quotation marks: accepted
    )
    checks, sentences = V.verify(ans, [p], min_quote_words=6, leaf_texts={})
    codes = {c.n: c.code for c in checks}
    assert codes == {1: QueryCode.NOT_VERBATIM, 2: QueryCode.SOURCE_MISSING, 3: QueryCode.TOO_SHORT, 4: None}
    assert checks[1].chunk_id is None and not checks[1].found
    assert checks[2].words == 5 and checks[2].verbatim
    assert [s.backed for s in sentences] == [False, False, False, True]


def test_short_quote_ok_when_it_is_a_whole_leaf(passage):
    parent = passage(
        "S1",
        "§ 9 Haustiere\n(1) Hunde sind nicht erlaubt.\n(2) Katzen sind nach Absprache erlaubt.",
        level="parent",
        ordinal=20,
    )
    leaf = f"{parent.chunk_id[:8]}:00021"
    ans = answer((1, "S1", "Hunde sind nicht erlaubt."), (2, "S1", "Katzen sind nach Absprache"))
    checks, _ = V.verify(ans, [parent], min_quote_words=6, leaf_texts={leaf: "(1) Hunde sind nicht erlaubt."})
    assert checks[1].code is QueryCode.TOO_SHORT and not checks[1].whole_leaf
    assert checks[0].code is QueryCode.TOO_SHORT  # "(1) ..." is the leaf, the quote without "(1)" is not
    checks, _ = V.verify(
        answer((1, "S1", "(1) Hunde sind nicht erlaubt.")),
        [parent],
        min_quote_words=6,
        leaf_texts={leaf: "(1) Hunde sind nicht erlaubt."},
    )
    assert checks[0].code is None and checks[0].whole_leaf
    short_leaf = passage("S2", "Rauchen verboten.", ordinal=30)
    [c], _ = V.verify(answer((1, "S2", "Rauchen verboten.")), [short_leaf], min_quote_words=6, leaf_texts={})
    assert c.code is None and c.whole_leaf


def test_sentence_backed_when_one_cite_survives(passage):
    p = _lease(passage)
    good = "Die Kaution beträgt drei Monats- mieten und ist"
    ans = answer(
        (1, "S1", "erfunden und nicht im Text vorhanden hier"),
        (2, "S1", good),
        sentences=[
            AnswerSentence(text="A.", cites=[1, 2]),
            AnswerSentence(text="B.", cites=[1]),
            AnswerSentence(text="C.", cites=[]),
        ],
    )
    _, sentences = V.verify(ans, [p], min_quote_words=6, leaf_texts={})
    assert [s.backed for s in sentences] == [True, False, False]


def test_page_of_and_merge_lines():
    starts = [0, 10, 25]
    assert [V.page_of(starts, o) for o in (0, 9, 10, 24, 25, 99)] == [1, 1, 2, 2, 3, 3]
    words = [
        (10, 100, 40, 110),
        (45, 100, 80, 111),  # same line
        (10, 115, 50, 125),  # next line
        (300, 115, 340, 125),  # same y, right: same line
        (20, 115, 30, 125),  # same y but left of the line start: a new line (column change)
    ]
    assert V.merge_lines(words) == [(10, 100, 80, 111), (10, 115, 340, 125), (20, 115, 30, 125)]
    box = V._fraction(59.5, 84.2, 119.0, 168.4, 595.0, 842.0)
    assert (round(box.x, 3), round(box.y, 3), round(box.w, 3), round(box.h, 3)) == (0.1, 0.1, 0.1, 0.1)
    edge = V._fraction(500, 800, 700, 900, 595.0, 842.0)
    assert edge.x + edge.w <= 1.0 and edge.y + edge.h <= 1.0
