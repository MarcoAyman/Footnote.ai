"""Turn lifecycle on Postgres with a fake query function: Q0 errors, 202 + polling, order, traces, recovery."""

from __future__ import annotations

import threading
import time
import uuid

import pytest

from footnote.api import turns_runner
from footnote.retrieve.model import QUERY_STAGES, QueryRequest, QueryResult
from footnote.types import DocumentStatus, Provider, StageRecord, StageStatus, TurnStatus, utc_now_iso

CANARY = "Zq7canaryfrage"


def _stage(i: int, name: str, status=StageStatus.OK) -> StageRecord:
    return StageRecord(
        index=i,
        name=name,
        status=status,
        started_at=utc_now_iso(),
        ms=1,
        input={"n": 1},
        output={"n": 2},
        notes=["ok_code"],
        detail={"text": "secret passage"},
    )


def fake_query(delay: float = 0.0, log: list | None = None):
    def run(req: QueryRequest, *, conn, keys, settings, on_stage=None, until=None) -> QueryResult:
        if log is not None:
            log.append(("start", req.seq))
        stages = []
        for spec in QUERY_STAGES[:10]:
            rec = _stage(spec.index, spec.name)
            stages.append(rec)
            if on_stage:
                on_stage(rec)
            if spec.index == 3:
                time.sleep(delay)
        if log is not None:
            log.append(("end", req.seq))
        return QueryResult(
            status=TurnStatus.ANSWERED,
            language="de",
            query=req.question,
            answer="Antwort.",
            stages=stages,
            provider=req.provider,
            model="m",
        )

    return run


def make_session(env, *, ready=True, docs=1):
    from footnote.db.pool import connection
    from footnote.db.repos import documents, sessions

    _s, _client, keys = env
    with connection() as conn:
        sid = sessions.create(conn, keys=keys, title="t").id
        for i in range(docs):
            d = documents.insert_upload(
                conn, keys=keys, session_id=sid, file_bytes=uuid.uuid4().bytes, name=f"d{i}.pdf"
            )
            if ready:
                documents.set_status(conn, d.id, DocumentStatus.READY)
                conn.execute("UPDATE documents SET searchable = true WHERE id = %s", (d.id,))
    return sid


@pytest.fixture
def runner_env(env):
    s, client, keys = env()
    turns_runner.reset_runner()
    yield s, client, keys
    turns_runner.reset_runner()


def install(settings, query):
    turns_runner._RUNNER = turns_runner.TurnRunner(settings, query=query)
    return turns_runner._RUNNER


def poll(client, tid, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        body = client.get(f"/api/v1/turns/{tid}").json()
        if body["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("turn did not finish")


def test_q0_errors(runner_env):
    s, client, _keys = runner_env
    install(s, fake_query())
    sid = make_session(runner_env)
    empty = make_session(runner_env, ready=False)
    url = f"/api/v1/sessions/{sid}/turns"
    assert client.post(f"/api/v1/sessions/{uuid.uuid4()}/turns", json={"message": "x"}).status_code == 404
    assert client.post(url, json={"message": "x" * (s.sessions.max_message_chars + 1)}).status_code == 422
    assert client.post(url, json={"message": "x", "document_ids": [str(uuid.uuid4())]}).status_code == 404
    r = client.post(f"/api/v1/sessions/{empty}/turns", json={"message": "x"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "no_documents"
    from footnote.db.pool import connection
    from footnote.db.repos import sessions
    from footnote.types import SessionStatus

    with connection() as conn:
        sessions.set_status(conn, sid, SessionStatus.COMPACTING)
    r = client.post(url, json={"message": "x"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "compaction_in_progress"
    with connection() as conn:
        sessions.set_status(conn, sid, SessionStatus.ACTIVE)
        conn.execute("UPDATE sessions SET turn_count = %s WHERE id = %s", (s.sessions.max_turns, sid))
    r = client.post(url, json={"message": "x"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "turn_cap_reached"
    assert client.post(url, json={"message": "x"}, headers={"X-Footnote-Client": ""}).status_code == 403


def test_202_polling_traces_and_canary(runner_env, caplog):
    s, client, _keys = runner_env
    install(s, fake_query(delay=0.4))
    sid = make_session(runner_env)
    r = client.post(f"/api/v1/sessions/{sid}/turns", json={"message": f"Frage {CANARY}"})
    assert r.status_code == 202 and r.json()["status"] == "running" and r.json()["seq"] == 1
    tid = r.json()["id"]
    seen = None
    for _ in range(100):
        b = client.get(f"/api/v1/turns/{tid}").json()
        if b["status"] == "running" and b["stages"]:
            seen = b
            break
        time.sleep(0.02)
    assert seen is not None and seen["stage"] and len(seen["stages"]) < 11
    done = poll(client, tid)
    assert done["status"] == "answered" and done["outcome"] == "answered" and done["answer"] == "Antwort."
    assert [x["name"] for x in done["stages"]][-1] == "store"
    assert client.get(f"/api/v1/turns/{tid}").headers["cache-control"] == "no-store"
    lst = client.get(f"/api/v1/sessions/{sid}/turns").json()["turns"]
    assert [t["id"] for t in lst] == [tid]

    from footnote.db.pool import connection

    with connection() as conn:
        rows = conn.execute(
            "SELECT summary::text, name FROM traces WHERE subject_id = %s ORDER BY stage", (tid,)
        ).fetchall()
        assert len(rows) == 11
        assert all(CANARY not in r[0] and "secret passage" not in r[0] for r in rows)
        cols = conn.execute("SELECT error_code, refusal_reason FROM turns WHERE id = %s", (tid,)).fetchone()
        assert CANARY not in str(cols)
        raw = conn.execute("SELECT payload_enc FROM traces WHERE subject_id = %s LIMIT 1", (tid,)).fetchone()[
            0
        ]
        assert b"secret passage" not in bytes(raw)
    assert CANARY not in caplog.text


def test_turns_of_one_session_run_in_seq_order(runner_env):
    s, client, _keys = runner_env
    log: list = []
    install(s, fake_query(delay=0.2, log=log))
    sid = make_session(runner_env)
    ids = [
        client.post(f"/api/v1/sessions/{sid}/turns", json={"message": f"q{i}"}).json()["id"] for i in range(3)
    ]
    for t in ids:
        poll(client, t)
    assert log == [("start", 1), ("end", 1), ("start", 2), ("end", 2), ("start", 3), ("end", 3)]


def test_recover_marks_running_interrupted(runner_env):
    s, client, keys = runner_env
    from footnote.db.pool import connection
    from footnote.db.repos import turns

    sid = make_session(runner_env)
    with connection() as conn:
        t = turns.create(conn, keys=keys, session_id=sid, question="q", provider=Provider.OLLAMA)
    with connection() as conn:
        assert turns_runner.TurnRunner(s).recover(conn) >= 1
    b = client.get(f"/api/v1/turns/{t.id}").json()
    assert b["status"] == "failed" and b["error"]["code"] == "interrupted"


def test_runner_failure_is_internal_error(runner_env):
    s, client, _keys = runner_env

    def boom(*a, **k):
        raise RuntimeError("secret text " + CANARY)

    install(s, boom)
    sid = make_session(runner_env)
    tid = client.post(f"/api/v1/sessions/{sid}/turns", json={"message": "q"}).json()["id"]
    b = poll(client, tid)
    assert b["status"] == "failed" and b["error"]["code"] == "internal_error"
    assert CANARY not in str(b["error"])


def test_session_routes(runner_env):
    _s, client, _keys = runner_env
    r = client.post("/api/v1/sessions", json={})
    assert r.status_code == 201
    body = r.json()
    sid = body["id"]
    assert body["title"] == "Neue Sitzung" and body["document_count"] == 0 and body["turn_count"] == 0
    assert (
        client.post("/api/v1/sessions", json={"title": "x"}, headers={"X-Footnote-Client": ""}).status_code
        == 403
    )
    assert client.get(f"/api/v1/sessions/{sid}").json()["id"] == sid
    p = client.patch(f"/api/v1/sessions/{sid}", json={"title": "Neu", "provider": "nvidia"}).json()
    assert p["title"] == "Neu" and p["provider"] == "nvidia"
    assert sid in [x["id"] for x in client.get("/api/v1/sessions").json()["sessions"]]
    assert client.delete(f"/api/v1/sessions/{sid}").status_code == 204
    assert client.get(f"/api/v1/sessions/{sid}").status_code == 404
    assert client.get(f"/api/v1/sessions/{uuid.uuid4()}/memory").status_code == 404


def test_chunk_and_page_errors(runner_env):
    _s, client, _keys = runner_env
    assert client.get("/api/v1/chunks/nonsense").status_code == 400
    assert client.get("/api/v1/chunks/deadbeef:00001").status_code == 404
    r = client.get("/api/v1/chunks/deadbeef:00001")
    assert r.headers["cache-control"] == "no-store"
    assert client.get(f"/api/v1/documents/{uuid.uuid4()}/pages/1/meta").status_code == 404


def test_providers(runner_env, monkeypatch):
    from footnote.llm import probe

    s, client, _keys = runner_env
    st = probe.cached_status(s)
    monkeypatch.setattr(probe, "probe_light", lambda settings=None: st)
    monkeypatch.setattr(probe, "probe_full", lambda settings=None: st)
    for method, path in (("get", "/api/v1/providers"), ("post", "/api/v1/providers/probe")):
        r = getattr(client, method)(path)
        assert r.status_code == 200 and set(r.json()["providers"]) == {"ollama", "nvidia"}


_ = threading
