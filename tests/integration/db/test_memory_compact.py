"""Memory on Postgres: compact (status, order, failures, local only), rescue, and a scripted 12-turn session."""

import json

import httpx
import pytest
import respx

from footnote.db.repos import notes, sessions, turns
from footnote.memory import compact, tokens, tracker
from footnote.memory import window as w
from footnote.retrieve.model import HistoryTurn
from footnote.types import Provider, SessionStatus, TurnStatus

LOCAL = "http://127.0.0.1:11434/v1/chat/completions"
CLOUD = "https://integrate.api.nvidia.com/v1/chat/completions"
PARA = "Der Mieter zahlt die Miete bis zum dritten Werktag eines jeden Monats. "


def llm(content):
    return {"model": "m", "choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 9}}


def _mk(conn, keys, n, *, provider=Provider.OLLAMA, answer="Antwort", failed=()):
    s = sessions.create(conn, keys=keys, title="t", provider=provider)
    ids = {}
    for i in range(1, n + 1):
        t = turns.create(conn, keys=keys, session_id=s.id, question=f"Frage {i}?", provider=provider)
        if i in failed:
            turns.finish(conn, t.id, keys=keys, status=TurnStatus.FAILED, error_code="internal_error")
        else:
            turns.finish(
                conn,
                t.id,
                keys=keys,
                status=TurnStatus.ANSWERED,
                answer=f"{answer} {i}",
                citations=[{"anchor": "§ 535 BGB"}],
            )
        ids[i] = t.id
    conn.commit()
    return s, ids


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    import footnote.llm.client as c

    orig = c.LLMClient.__init__
    monkeypatch.setattr(
        c.LLMClient, "__init__", lambda self, p, **kw: orig(self, p, **{**kw, "sleep": lambda _: None})
    )


@respx.mock
def test_compact_status_order_local_only(conn, keys, db_settings):
    s, _ids = _mk(conn, keys, 4, provider=Provider.NVIDIA)
    cloud = respx.post(CLOUD).respond(200, json=llm("{}"))
    seen = []

    def answer(request):
        seen.append(sessions.get(conn, s.id, keys=keys).status)
        q = json.loads(request.content)["messages"][1]["content"]
        return httpx.Response(200, json=llm(json.dumps({"reply_gave": "Ergebnis zu " + q.split("\n")[1]})))

    local = respx.post(LOCAL).mock(side_effect=answer)
    res = compact.compact(conn, s.id, [2, 1], mode="trigger", keys=keys, settings=db_settings)
    assert res.noted == [1, 2] and res.failed == [] and local.call_count == 2 and not cloud.called
    assert seen == [SessionStatus.COMPACTING] * 2
    assert sessions.get(conn, s.id, keys=keys).status is SessionStatus.ACTIVE
    got = compact.load_notes(conn, s.id, keys=keys)
    assert [n.turn_seq for n in got] == [1, 2] and got[0].sources == ["§ 535 BGB"]
    assert got[0].user_message == "Frage 1?" and got[0].reply_gave.startswith("Ergebnis")


@respx.mock
def test_failed_note_leaves_turn_full_and_status_restored(conn, keys, db_settings, monkeypatch):
    s, ids = _mk(conn, keys, 3)
    respx.post(LOCAL).mock(side_effect=httpx.ConnectError("down"))
    res = compact.compact(conn, s.id, [1, 2], mode="trigger", keys=keys, settings=db_settings)
    assert res.noted == [] and res.failed == [1, 2]
    assert notes.get(conn, ids[1], keys=keys).why_null_code == "notes_off"
    assert compact.load_notes(conn, s.id, keys=keys) == []
    # an exception inside still restores the status
    monkeypatch.setattr(compact, "write_note", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(RuntimeError):
        compact.compact(conn, s.id, [3], mode="trigger", keys=keys, settings=db_settings)
    assert sessions.get(conn, s.id, keys=keys).status is SessionStatus.ACTIVE


@respx.mock
def test_rescue_all_but_last_two_then_last_two(conn, keys, db_settings):
    s, _ids = _mk(conn, keys, 5, failed=(2,))
    respx.post(LOCAL).respond(200, json=llm(json.dumps({"reply_gave": "kurz"})))
    hist = [
        HistoryTurn(seq=r.seq, question=r.question, answer=r.answer or "", status=r.status)
        for r in turns.list_for_session(conn, s.id, keys=keys)
    ]
    calls = []

    def still(ns):
        calls.append([n.turn_seq for n in ns])
        return len(ns) < 4  # overflows until all four complete turns are noted

    res, ns = compact.rescue(
        conn, s.id, hist, [], keep_last=2, still_overflows=still, keys=keys, settings=db_settings
    )
    assert calls == [[1, 3]] and res.noted == [1, 3, 4, 5] and res.mode == "rescue"
    assert [n.turn_seq for n in ns] == [1, 3, 4, 5]
    # not needed: only the first pass runs
    s2, _ = _mk(conn, keys, 4)
    h2 = [HistoryTurn(seq=i, question="q", answer="a", status=TurnStatus.ANSWERED) for i in range(1, 5)]
    res2, ns2 = compact.rescue(
        conn, s2.id, h2, [], keep_last=2, still_overflows=lambda n: False, keys=keys, settings=db_settings
    )
    assert res2.noted == [1, 2] and [n.turn_seq for n in ns2] == [1, 2]


@respx.mock
def test_twelve_turn_session_compacts_at_projected_line(conn, keys, db_settings):
    respx.post(LOCAL).respond(
        200, json=llm(json.dumps({"reply_gave": "Die Miete ist bis zum dritten Werktag fällig."}))
    )
    b = w.budget(Provider.OLLAMA, thinking=False, settings=db_settings)
    s = sessions.create(conn, keys=keys, title="t", provider=Provider.OLLAMA)
    system = 800
    answer = PARA * 40
    compacted_at = []
    first_cross = None
    full_est = 0
    for i in range(1, 13):
        t = turns.create(conn, keys=keys, session_id=s.id, question=f"Frage {i}?", provider=Provider.OLLAMA)
        turns.finish(conn, t.id, keys=keys, status=TurnStatus.ANSWERED, answer=answer)
        conn.commit()
        hist = [
            HistoryTurn(seq=r.seq, question=r.question, answer=r.answer or "", status=r.status)
            for r in turns.list_for_session(conn, s.id, keys=keys)
        ]
        ns = compact.load_notes(conn, s.id, keys=keys)
        d = tracker.decide(
            system_tokens=system, history=hist, notes=ns, budget=b, keep_last=2, settings=db_settings
        )
        if first_cross is None and not ns:
            full_est = sum(tracker.turn_tokens(h, db_settings) for h in hist)
            if system + full_est + b.context_budget >= b.line_tokens and len(hist) > 2:
                first_cross = i
        if d.compact:
            compacted_at.append(i)
            compact.compact(conn, s.id, d.candidates, mode="trigger", keys=keys, settings=db_settings)
            ns = compact.load_notes(conn, s.id, keys=keys)
            after = tracker.decide(
                system_tokens=system, history=hist, notes=ns, budget=b, keep_last=2, settings=db_settings
            )
            assert after.projected < b.line_tokens  # the next request fits under the line
            assert after.projected + b.output_reserve <= b.window
    assert compacted_at and compacted_at[0] == first_cross and first_cross > 2
    assert len(compact.load_notes(conn, s.id, keys=keys)) == 10  # all but the last two answered turns
    assert tokens.count(answer) > 400
