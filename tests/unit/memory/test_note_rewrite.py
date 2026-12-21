"""write_note and rewrite against mocked HTTP (respx): local URL only, failure codes, windows of history."""

import json

import httpx
import pytest
import respx

from footnote.llm.fallback import Target
from footnote.memory import compact, rewrite
from footnote.retrieve.model import HistoryTurn, QueryCode
from footnote.types import Provider, TurnStatus

LOCAL = "http://127.0.0.1:11434/v1/chat/completions"
CLOUD = "https://integrate.api.nvidia.com/v1/chat/completions"
TARGET = [Target(Provider.OLLAMA, "qwen3.5:9b-16k")]


def reply(content):
    return {"model": "m", "choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 9}}


def turn(seq, st=TurnStatus.ANSWERED):
    return HistoryTurn(seq=seq, question=f"Frage {seq}", answer=f"Antwort {seq} [1]", status=st)


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    import footnote.llm.client as c

    monkeypatch.setattr(c.time, "sleep", lambda _: None)
    orig = c.LLMClient.__init__

    def init(self, profile, **kw):
        kw["sleep"] = lambda _: None
        orig(self, profile, **kw)

    monkeypatch.setattr(c.LLMClient, "__init__", init)


@respx.mock
def test_note_ok_cut_to_words_and_local_only(make_settings):
    s = make_settings({"memory": {"note_reply_max_words": 5}}, env={"NVIDIA_API_KEY": "nvapi-fake"})
    cloud = respx.post(CLOUD).respond(200, json=reply("{}"))
    local = respx.post(LOCAL).respond(
        200, json=reply(json.dumps({"reply_gave": "eins zwei drei vier fünf sechs sieben"}))
    )
    n = compact.write_note(turn(3), ["§ 535 BGB"], settings=s)
    assert n.reply_gave == "eins zwei drei vier fünf" and n.why_null_code is None
    assert (n.turn_seq, n.user_message, n.sources) == (3, "Frage 3", ["§ 535 BGB"])
    assert local.called and not cloud.called
    body = json.loads(local.calls[0].request.content)
    assert body["response_format"]["type"] == "json_schema" and "Antwort 3" in body["messages"][1]["content"]


@respx.mock
@pytest.mark.parametrize(
    ("mock", "code"),
    [
        (lambda: respx.post(LOCAL).respond(200, json=reply("not json")), "note_failed"),
        (lambda: respx.post(LOCAL).respond(400), "note_failed"),
        (lambda: respx.post(LOCAL).mock(side_effect=httpx.ConnectError("x")), "notes_off"),
    ],
)
def test_note_failures(settings, mock, code):
    mock()
    n = compact.write_note(turn(1), [], settings=settings)
    assert n.why_null_code == code and n.reply_gave == ""


@respx.mock
def test_rewrite_not_run_first_turn(settings):
    r = respx.post(LOCAL).respond(200, json=reply("{}"))
    for seq, hist in [(1, [turn(1)]), (None, [turn(1)]), (2, []), (3, [turn(1, TurnStatus.FAILED)])]:
        d = rewrite.rewrite("und dort?", hist, targets=TARGET, seq=seq, settings=settings)
        assert not d.ran and d.code is QueryCode.FIRST_TURN and d.query == "und dort?"
    assert not r.called


@respx.mock
def test_rewrite_last_two_answered_and_failure(settings):
    route = respx.post(LOCAL).respond(
        200, json=reply(json.dumps({"query": "Kündigungsfrist Mietvertrag Mieter"}))
    )
    hist = [turn(1), turn(2), turn(3, TurnStatus.FAILED), turn(4)]
    d = rewrite.rewrite("und für Mieter?", hist, targets=TARGET, seq=5, settings=settings)
    assert d.ran and d.query == "Kündigungsfrist Mietvertrag Mieter" and d.source_turns == [2, 4]
    text = json.loads(route.calls[0].request.content)["messages"][1]["content"]
    assert "Q2: Frage 2" in text and "Q4:" in text and "Q1:" not in text and "und für Mieter?" in text
    respx.post(LOCAL).respond(200, json=reply("kaputt"))
    f = rewrite.rewrite("und für Mieter?", hist, targets=TARGET, seq=5, settings=settings)
    assert f.code is QueryCode.REWRITE_FAILED and f.query == "und für Mieter?" and f.ran
