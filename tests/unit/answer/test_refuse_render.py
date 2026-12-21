"""Q9 decide (every Q12 row), rendered answer renumbering, API citations, history answer."""

from __future__ import annotations

import pytest

from footnote.answer import prompt as P
from footnote.answer import render as R
from footnote.answer.refuse import decide
from footnote.retrieve.model import (
    AnswerCitation,
    AnswerSentence,
    CitationCheck,
    ModelAnswer,
    QueryCode,
    QuoteBox,
    RefusalDecision,
    SentenceCheck,
)
from footnote.types import RefusalReason

ANSWERED = ModelAnswer(
    status="answered",
    language="de",
    sentences=[AnswerSentence(text="A.", cites=[1])],
    citations=[AnswerCitation(n=1, source="S1", quote="q")],
)
NOT_COVERED = ModelAnswer(status="not_covered", language="de", reason="nicht enthalten")
CODE = RefusalDecision(
    refuse=True, reason=RefusalReason.CODE_LAW_NOT_IN_SCOPE, stage=2, codes=["law_not_in_scope:STGB"]
)


def sc(text: str, cites: list[int], backed: bool) -> SentenceCheck:
    return SentenceCheck(text=text, cites=cites, backed=backed)


@pytest.mark.parametrize(
    ("code", "ans", "sentences", "outcome", "reason", "stage"),
    [
        (CODE, None, [], "refused", RefusalReason.CODE_LAW_NOT_IN_SCOPE, 2),
        (
            CODE,
            ANSWERED,
            [sc("A.", [1], True)],
            "refused",
            RefusalReason.CODE_LAW_NOT_IN_SCOPE,
            2,
        ),  # code wins
        (
            RefusalDecision(
                refuse=True, reason=RefusalReason.CODE_NO_EVIDENCE, stage=4, codes=["grade_none"]
            ),
            None,
            [],
            "refused",
            RefusalReason.CODE_NO_EVIDENCE,
            4,
        ),
        (None, NOT_COVERED, [], "refused", RefusalReason.MODEL, 9),
        (None, ANSWERED, [sc("A.", [1], False)], "refused", RefusalReason.VERIFY_NONE_BACKED, 8),
        (
            None,
            ANSWERED.model_copy(update={"sentences": []}),
            [],
            "refused",
            RefusalReason.VERIFY_NONE_BACKED,
            8,
        ),
        (None, None, [], "refused", RefusalReason.VERIFY_NONE_BACKED, 8),
        (None, ANSWERED, [sc("A.", [1], True), sc("B.", [2], False)], "partial", None, 9),
        (None, ANSWERED, [sc("A.", [1], True), sc("B.", [2], True)], "answered", None, 9),
        (
            RefusalDecision(refuse=False, stage=2),
            ANSWERED,
            [sc("A.", [1], True)],
            "answered",
            None,
            9,
        ),  # a non-refusing code decision passes
    ],
)
def test_decide_table(code, ans, sentences, outcome, reason, stage):
    out, d = decide(code_refusal=code, answer=ans, sentences=sentences)
    assert out == outcome and d.reason == reason and d.stage == stage
    assert d.refuse is (outcome == "refused")


def check(n: int, cut: QueryCode | None = None, **kw) -> CitationCheck:
    base = {
        "n": n,
        "source": "S1",
        "chunk_id": "11111111:00012",
        "found": True,
        "verbatim": cut is None,
        "words": 8,
        "whole_leaf": False,
        "page": 3,
        "page_end": 3,
        "char_start": 1000,
        "char_end": 1010,
        "code": cut,
    }
    base.update(kw)
    return CitationCheck(**base)


@pytest.fixture
def raw(settings):
    return P.load_prompts(settings).raw


def test_render_answer_renumbers_in_first_use_order(raw):
    sentences = [
        sc("Erstens gilt X.", [3], True),
        sc(" Zweitens gilt Y. ", [1, 3, 3], True),
        sc("Drittens Z.", [2], False),  # its only cite was cut
        sc("Viertens W.", [2, 1], True),  # 2 cut, 1 survives
    ]
    checks = [check(1), check(2, QueryCode.NOT_VERBATIM), check(3)]
    text, unbacked, renumber = R.render_answer(sentences, checks, language="de", prompts=raw)
    assert renumber == {3: 1, 1: 2}
    assert text == "Erstens gilt X. [1] Zweitens gilt Y. [2][1] Viertens W. [2]"
    assert unbacked == ["Drittens Z."]
    plain = R.with_unbacked(text, unbacked, language="en", prompts=raw)
    assert plain.endswith("Not from your documents:\n- Drittens Z.")
    assert R.with_unbacked(text, [], language="de", prompts=raw) == text


def test_refusal_answer(raw):
    assert (
        R.refusal_answer(RefusalReason.MODEL, "en", raw) == "The passages found do not answer this question."
    )
    assert R.refusal_answer("code:law_not_in_scope", "de", raw).startswith("Das genannte Gesetz")


def test_citations_from_checks(passage):
    text = "Die Kaution beträgt drei\nMonatsmieten.\fSeite zwei hat den Rest des Satzes."
    p = passage(
        "S1",
        text,
        char_start=1000,
        page_start=3,
        ordinal=12,
        leaf_ids=["11111111:00013"],
        score=0.5,
        anchor_section="12",
    )
    p2 = passage(
        "S2", "Zweiter Block mit genug Worten hier.", ordinal=40, anchor_label=None, printed_page="7"
    )
    across = 1000 + text.index("Monatsmieten")
    checks = [
        check(1, char_start=1000, char_end=1000 + text.index(".") + 1),
        check(2, QueryCode.TOO_SHORT),
        check(3, source="S2", chunk_id=p2.chunk_id, page=1, page_end=1, char_start=0, char_end=13),
        check(4, char_start=across, char_end=1000 + len(text), page=3, page_end=4, box_precision="line"),
    ]
    b3, b4 = QuoteBox(x=0.1, y=0.2, w=0.3, h=0.05, page=3), QuoteBox(x=0.1, y=0.1, w=0.5, h=0.05, page=4)
    b1 = QuoteBox(x=0.2, y=0.2, w=0.2, h=0.05, page=1)
    renumber = {3: 1, 1: 2, 4: 3}
    cites = R.citations(checks, renumber, [p, p2], boxes={1: [b3], 3: [b1], 4: [b3, b4]}, top_score=0.04)
    assert [c.n for c in cites] == [1, 2, 3]
    c1, c2, c3 = cites
    assert (
        c1.chunk_id == p2.chunk_id and c1.anchor == "S. 7" and c1.boxes == [b1] and c1.box_precision == "word"
    )
    assert c1.score is None and c1.section is None and c1.quote == "Zweiter Block"
    assert c2.quote == "Die Kaution beträgt drei Monatsmieten." and c2.boxes == [b3]
    assert c2.anchor == "§ 12 Abs. 1" and c2.section == "12" and c2.score == 0.5  # Passage fields
    assert (c2.page, c2.printed_page) == (3, "1") and c2.verified
    assert (
        (c3.page, c3.page_end) == (3, 4)
        and [b.page for b in c3.boxes] == [3, 4]
        and c3.box_precision == "line"
    )
    # overrides win over the Passage fields; a check without boxes gets none and precision `page`
    [o] = R.citations(
        checks[:1],
        {1: 1},
        [p],
        boxes={},
        top_score=0.04,
        scores={"11111111:00013": 0.03},
        sections={p.chunk_id: "4"},
    )
    assert o.score == pytest.approx(0.75) and o.section == "4" and o.boxes == [] and o.box_precision == "page"


def test_history_answer_never_contains_a_quote(passage):
    p = passage("S1", "Die Kaution beträgt drei Monatsmieten und mehr.", ordinal=12)
    [c] = R.citations(
        [check(1, char_start=0, char_end=36, page=1, page_end=1)], {1: 1}, [p], boxes={}, top_score=None
    )
    out = R.history_answer("Die Kaution beträgt drei Monatsmieten. [1]  ", [c])
    assert out == "Die Kaution beträgt drei Monatsmieten. [1]\n[1] § 12 Abs. 1, Mietvertrag (synthetisch)"
    assert c.quote not in out.split("\n", 1)[1]
    assert R.history_answer("Nur Text.", []) == "Nur Text."
