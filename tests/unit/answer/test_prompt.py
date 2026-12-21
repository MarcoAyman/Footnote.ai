"""Q6 prompt: exact messages (golden), language, context rendering, response_format."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from footnote.answer import prompt as P
from footnote.retrieve.model import HistoryTurn, Note
from footnote.types import TurnStatus

GOLDEN = Path(__file__).parent / "fixtures" / "messages_golden.json"


@pytest.fixture
def prompts(settings):
    return P.load_prompts(settings)


def _inputs(passage):
    passages = [
        passage("S2", "Die Kaution beträgt drei Monatsmieten und ist in drei Raten zahlbar.", ordinal=7),
        passage(
            "S1",
            "Das Mietverhältnis beginnt am 1. März und läuft auf unbestimmte Zeit.\fEs kann mit drei Monaten "
            "Frist gekündigt werden.",
            ordinal=3,
            anchor_label=None,
            printed_page="ii",
        ),
    ]
    history = [
        HistoryTurn(
            seq=1,
            question="Wann beginnt der Mietvertrag?",
            answer="Der Vertrag beginnt am 1. März. [1]\n[1] § 3 Abs. 1, Mietvertrag (synthetisch)",
            status=TurnStatus.ANSWERED,
        )
    ]
    notes = [
        Note(
            turn_seq=0,
            user_message="Who are the parties?",
            reply_gave="The parties are A and B.",
            sources=["§ 1"],
        ),
        Note(turn_seq=-1, user_message="failed one", reply_gave="", why_null_code="note_failed"),
    ]
    return passages, history, notes


def _messages(passage, prompts):
    passages, history, notes = _inputs(passage)
    return P.build_messages(
        question="How much is the deposit?",
        language="en",
        passages=passages,
        history=history,
        notes=notes,
        prompts=prompts,
    )


def test_build_messages_golden(passage, prompts):
    msgs = _messages(passage, prompts)
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(msgs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert msgs == json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_messages_shape_and_rules(passage, prompts):
    msgs = _messages(passage, prompts)
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    system = msgs[0]["content"]
    assert "Write the answer in English" in system
    assert "Turn 0: asked" in system and "failed one" not in system  # a failed note is never shown
    # earlier turns carry labels only: the history answer as given, never a passage of that turn
    assert msgs[2]["content"].endswith("[1] § 3 Abs. 1, Mietvertrag (synthetisch)")
    assert "Kaution" not in msgs[2]["content"]
    user = msgs[-1]["content"]
    assert user.index("[S1]") < user.index("[S2]")  # label order, not input order
    assert "[S1] Mietvertrag (synthetisch) | S. ii | page 1-2" in user
    assert user.endswith("QUESTION:\nHow much is the deposit?")
    passages = _inputs(passage)[0]
    de = P.build_messages(
        question="Q", language="de", passages=passages, history=[], notes=[], prompts=prompts
    )
    assert "Write the answer in German" in de[0]["content"] and "Notes on earlier" not in de[0]["content"]
    assert len(de) == 2


def test_render_context_and_note(passage, prompts):
    ps = [passage(f"S{i}", f"Text {i}", ordinal=i) for i in (10, 2, 1)]
    ctx = P.render_context(ps, prompts)
    assert [block.split("]")[0] for block in ctx.split("\n\n")] == ["[S1", "[S2", "[S10"]
    assert ctx.startswith("[S1] Mietvertrag (synthetisch) | § 1 Abs. 1 | page 1\nText 1")
    no_title = passage("S1", "x", title=None)
    assert P.render_context([no_title], prompts).startswith("[S1] lease.pdf |")
    note = Note(turn_seq=4, user_message="Is it {late}?", reply_gave="It said no.", sources=["§ 2", "§ 3"])
    assert (
        P.render_note(note, prompts)
        == '- Turn 4: asked "Is it {late}?"; the answer gave: It said no. Sources: § 2, § 3'
    )


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("Wie lange ist die Kündigungsfrist für den Mieter?", "de"),
        ("What is the notice period for the tenant?", "en"),
        ("Muss ich die Kaution zurückzahlen?", "de"),
        ("Can the landlord keep the deposit under § 551 BGB?", "en"),
        ("§ 573c BGB", "de"),
        ("", "de"),
        ("Kündigung", "de"),
        ("deposit", "de"),  # no signal: tie -> de
        ("Is the clause in § 4 valid and does it apply to my lease?", "en"),
        ("Gilt § 4 auch für Untermieter?", "de"),
    ],
)
def test_detect_language(text, lang):
    assert P.detect_language(text) == lang


def test_response_format_and_sha(prompts, settings):
    rf = P.response_format(prompts)
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["name"] == "answer" and rf["json_schema"]["strict"] is True
    schema = rf["json_schema"]["schema"]
    # constrained decoding writes keys in schema order: the quotes come before the sentences that cite them
    order = ["status", "language", "citations", "sentences", "reason"]
    assert schema["required"] == order and list(schema["properties"]) == order
    assert schema["properties"]["sentences"]["items"]["properties"]["cites"]["minItems"] == 1
    again = P.load_prompts(settings)
    assert again.sha256 == prompts.sha256 and len(prompts.sha256) == 64
