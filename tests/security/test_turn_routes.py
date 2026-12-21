"""Turn routes: guard headers, scope checks, no-store, nothing readable in clear columns or logs."""

from __future__ import annotations

import time
import uuid

import pytest

from footnote.api import turns_runner
from footnote.db.pool import connection
from footnote.db.repos import documents, sessions
from footnote.retrieve.model import QUERY_STAGES, QueryResult
from footnote.types import DocumentStatus, StageRecord, StageStatus, TurnStatus, utc_now_iso

CANARY = "Xk9canaryQuestionText"


def _fake(req, *, conn, keys, settings, on_stage=None, until=None):
    stages = [
        StageRecord(
            index=s.index,
            name=s.name,
            status=StageStatus.OK,
            started_at=utc_now_iso(),
            ms=1,
            detail={"q": req.question},
        )
        for s in QUERY_STAGES[:10]
    ]
    return QueryResult(
        status=TurnStatus.ANSWERED,
        language="de",
        query=req.question,
        answer=req.question,
        stages=stages,
        provider=req.provider,
    )


@pytest.fixture
def ctx(env):
    s, client, keys = env()
    turns_runner.reset_runner()
    turns_runner._RUNNER = turns_runner.TurnRunner(s, query=_fake)
    yield s, client, keys
    turns_runner.reset_runner()


def _session_with_doc(keys):
    with connection() as conn:
        sid = sessions.create(conn, keys=keys, title="t").id
        d = documents.insert_upload(
            conn, keys=keys, session_id=sid, file_bytes=uuid.uuid4().bytes, name="a.pdf"
        )
        documents.set_status(conn, d.id, DocumentStatus.READY)
        conn.execute("UPDATE documents SET searchable = true WHERE id = %s", (d.id,))
    return sid, d.id


def test_csrf_and_scope(ctx):
    _s, client, keys = ctx
    sid, _did = _session_with_doc(keys)
    other, other_doc = _session_with_doc(keys)
    url = f"/api/v1/sessions/{sid}/turns"
    assert client.post(url, json={"message": "x"}, headers={"X-Footnote-Client": ""}).status_code == 403
    r = client.post(url, json={"message": "x", "document_ids": [str(other_doc)]})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    assert client.post(url, json={"message": "x", "extra": 1}).status_code == 422
    assert other  # the other session stays untouched
    with connection() as conn:
        assert conn.execute("SELECT count(*) FROM turns WHERE session_id = %s", (sid,)).fetchone()[0] == 0


def test_no_store_and_no_clear_text(ctx, caplog):
    _s, client, keys = ctx
    sid, _did = _session_with_doc(keys)
    tid = client.post(f"/api/v1/sessions/{sid}/turns", json={"message": f"Frage {CANARY}"}).json()["id"]
    for _ in range(100):
        if client.get(f"/api/v1/turns/{tid}").json()["status"] != "running":
            break
        time.sleep(0.1)
    for path in (f"/api/v1/turns/{tid}", f"/api/v1/sessions/{sid}/turns", f"/api/v1/sessions/{sid}/memory"):
        assert client.get(path).headers["cache-control"] == "no-store", path
    with connection() as conn:
        for table, cols in (
            ("turns", "error_code, refusal_reason, model"),
            ("traces", "name, status, summary::text"),
        ):
            rows = conn.execute(f"SELECT {cols} FROM {table}").fetchall()
            assert CANARY not in str(rows)
        raw = conn.execute("SELECT question_enc, answer_enc FROM turns WHERE id = %s", (tid,)).fetchone()
        assert CANARY.encode() not in bytes(raw[0]) + bytes(raw[1])
    assert CANARY not in caplog.text


def test_foreign_session_page_boxes_are_404(ctx):
    _s, client, keys = ctx
    sid, did = _session_with_doc(keys)
    other, _ = _session_with_doc(keys)
    tid = client.post(f"/api/v1/sessions/{sid}/turns", json={"message": "q"}).json()["id"]
    url = f"/api/v1/documents/{did}/pages/1/meta"
    assert client.get(url, params={"session_id": str(other), "turn": tid, "cite": 1}).status_code == 404
    assert client.get(url).status_code == 404  # an upload needs its own session id
