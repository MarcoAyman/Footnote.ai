"""Record real API bodies for the web contract check (Q17): synthetic lease only, real database and Ollama.

Skips until retrieval (P4-A) and the answer stages (P4-B) are built, or when the local models are not reachable.
Writes one file per exchange into `paths.recorded_dir` (format in its README) with the canonical JSON writer.
The session is deleted at the end (that exchange is recorded as the last one).
"""

from __future__ import annotations

import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from footnote.api.app import create_app
from footnote.runs.canonical import write_json
from footnote.settings import get_settings

ROOT = Path(__file__).resolve().parents[3]
LEASE = ROOT / "data" / "samples" / "Mietvertrag_Mueller.pdf"
HOST = "127.0.0.1:8040"
CSRF = {"X-Footnote-Client": "1"}
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _built() -> bool:
    from footnote.retrieve import lexical

    try:
        lexical.get_store()
    except NotImplementedError:
        return False
    return True


@pytest.fixture(scope="module")
def client():
    if not LEASE.is_file() or not _built():
        pytest.skip("P4-A not built or lease missing")
    s = get_settings()
    with TestClient(create_app(s), base_url=f"http://{HOST}", headers=CSRF) as c:
        yield c


def test_record_bodies(client):
    s = get_settings()
    out = s.resolve(s.paths.recorded_dir)
    out.mkdir(parents=True, exist_ok=True)

    def rec(name, method, path, resp, body=True):
        item = {"method": method, "path": path, "status": resp.status_code}
        if body and resp.status_code != 204:
            item["body"] = resp.json()
        write_json(out / f"{name}.json", item)
        return resp

    p = rec("get_providers", "GET", "/api/v1/providers", client.get("/api/v1/providers"))
    avail = {k: v["available"] for k, v in p.json()["providers"].items()}
    if not avail.get("ollama"):
        pytest.skip("local model unavailable")
    sess = rec(
        "post_sessions",
        "POST",
        "/api/v1/sessions",
        client.post("/api/v1/sessions", json={"title": "Mietvertrag"}),
    )
    sid = sess.json()["id"]
    try:
        up = client.post(
            f"/api/v1/sessions/{sid}/documents",
            files={"file": ("Mietvertrag_Mueller.pdf", LEASE.read_bytes(), "application/pdf")},
        )
        assert up.status_code == 202
        from footnote.worker.loop import work_once

        for _ in range(20):
            if not work_once():
                break
        docs = client.get(f"/api/v1/sessions/{sid}/documents").json()["documents"]
        did = docs[0]["id"]
        assert docs[0]["status"] == "ready" and docs[0]["searchable"], docs[0]
        rec("get_session", "GET", f"/api/v1/sessions/{sid}", client.get(f"/api/v1/sessions/{sid}"))

        def ask(msg):
            r = client.post(f"/api/v1/sessions/{sid}/turns", json={"message": msg})
            assert r.status_code == 202, r.text
            return r

        r = rec(
            "post_sessions_turns",
            "POST",
            f"/api/v1/sessions/{sid}/turns",
            ask("Wie hoch ist die Kaltmiete laut Mietvertrag?"),
        )
        tid = r.json()["id"]
        for _ in range(600):
            t = client.get(f"/api/v1/turns/{tid}")
            if t.json()["status"] != "running":
                break
            time.sleep(0.5)
        rec("get_turn_answered", "GET", f"/api/v1/turns/{tid}", t)
        r2 = ask("Was sagt § 1 StGB?")
        tid2 = r2.json()["id"]
        for _ in range(600):
            t2 = client.get(f"/api/v1/turns/{tid2}")
            if t2.json()["status"] != "running":
                break
            time.sleep(0.5)
        rec("get_turn_refused", "GET", f"/api/v1/turns/{tid2}", t2)
        rec("get_turns", "GET", f"/api/v1/sessions/{sid}/turns", client.get(f"/api/v1/sessions/{sid}/turns"))
        rec(
            "get_memory",
            "GET",
            f"/api/v1/sessions/{sid}/memory",
            client.get(f"/api/v1/sessions/{sid}/memory"),
        )
        cites = t.json()["citations"]
        if cites:
            c = cites[0]
            rec(
                "get_chunk",
                "GET",
                f"/api/v1/chunks/{c['chunk_id']}",
                client.get(f"/api/v1/chunks/{c['chunk_id']}", params={"session_id": sid}),
            )
            rec(
                "get_page_meta",
                "GET",
                f"/api/v1/documents/{did}/pages/{c['page']}/meta",
                client.get(
                    f"/api/v1/documents/{did}/pages/{c['page']}/meta",
                    params={"session_id": sid, "turn": tid, "cite": c["n"]},
                ),
            )
        from footnote.db.pool import connection
        from footnote.db.repos import sessions
        from footnote.types import SessionStatus

        with connection() as conn:
            sessions.set_status(conn, sid, SessionStatus.COMPACTING)
        rec(
            "post_sessions_turns_409_compaction",
            "POST",
            f"/api/v1/sessions/{sid}/turns",
            client.post(f"/api/v1/sessions/{sid}/turns", json={"message": "x"}),
        )
        with connection() as conn:
            sessions.set_status(conn, sid, SessionStatus.ACTIVE)
        # Public-text rule: the recorded ask may only show passages from redistributable library documents.
        lib = client.get("/api/v1/library").json()
        docs = lib.get("documents", lib) if isinstance(lib, dict) else lib
        public = [d["id"] for d in docs if d.get("redistributable") == "yes" and d.get("searchable", True)]
        assert public, "no redistributable library document to record /ask against"
        rec(
            "post_ask",
            "POST",
            "/api/v1/ask",
            client.post(
                "/api/v1/ask",
                json={"question": "Was sagt § 1 StGB?", "provider": "ollama", "document_ids": public},
            ),
        )
    finally:
        rec(
            "delete_session",
            "DELETE",
            f"/api/v1/sessions/{sid}",
            client.delete(f"/api/v1/sessions/{sid}"),
            body=False,
        )
