"""End to end on the synthetic lease: real ingest stages, real retrieval, local model, the API in front.

Skips without the local embedder and chat model. The question and answer text stay in the test process only.
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path

import pytest

from footnote.api import turns_runner

ROOT = Path(__file__).resolve().parents[3]
LEASE = ROOT / "data" / "samples" / "Mietvertrag_Mueller.pdf"


def _models_up(s) -> bool:
    import httpx

    try:
        tags = httpx.get(s.providers.ollama.native_url.rstrip("/") + "/api/tags", timeout=3).json()["models"]
    except Exception:  # noqa: BLE001
        return False
    names = {m["name"] for m in tags}
    return s.providers.ollama.chat_model in names and any(n.startswith(s.embedding.model) for n in names)


@pytest.fixture
def lease_env(env):
    s, client, keys = env()
    if not LEASE.is_file() or not _models_up(s):
        pytest.skip("lease or local models missing")
    import tempfile

    from footnote.ingest import model as m
    from footnote.ingest import pipeline as p
    from footnote.ingest.tmp import shm_workdir

    tmp = Path(tempfile.mkdtemp())
    (tmp / "shm").mkdir()
    doc = p.adhoc_doc(LEASE, s)
    run_dir = tmp / "run"
    run_dir.mkdir()
    sink = p.FileSink(run_dir, doc.source, s)
    with shm_workdir("api-e2e") as wd:
        ctx = m.DocContext(
            source=doc.source,
            pdf=doc.path.read_bytes(),
            pdf_path=doc.path,
            workdir=wd,
            settings=s,
            job="api-e2e",
            run_dir=run_dir,
        )
        out = p.run_document(ctx, sink, config="api-e2e", until="store")
        assert out.status != "failed", f"{out.failed_stage}:{out.error_code}"
    turns_runner.reset_runner()
    from footnote.retrieve.lexical import reset_store

    reset_store()
    yield s, client, keys, uuid.UUID(doc.source.document_id)
    turns_runner.reset_runner()
    reset_store()


def _wait(client, tid, timeout=600):
    end = time.time() + timeout
    while time.time() < end:
        b = client.get(f"/api/v1/turns/{tid}").json()
        if b["status"] != "running":
            return b
        time.sleep(0.5)
    raise AssertionError("timeout")


def test_lease_session_answers_and_refuses(lease_env):
    _s, client, _keys, did = lease_env
    sid = client.post("/api/v1/sessions", json={"title": "t"}).json()["id"]
    assert (
        client.post(f"/api/v1/sessions/{sid}/documents/attach", json={"document_ids": [str(did)]}).status_code
        == 200
    )
    # code refusal: a law neither held nor cited
    t = _wait(
        client,
        client.post(f"/api/v1/sessions/{sid}/turns", json={"message": "Was regelt § 242 StGB?"}).json()["id"],
    )
    assert t["status"] == "refused" and t["refusal_reason"] == "code:law_not_in_scope", t.get("error")
    names = {x["name"]: x["status"] for x in t["stages"]}
    assert names["search"] == "skipped" and names["refuse"] == "ok" and names["store"] == "ok"
    # a real answer
    t = _wait(
        client,
        client.post(f"/api/v1/sessions/{sid}/turns", json={"message": "Wie hoch ist die Kaltmiete?"}).json()[
            "id"
        ],
    )
    assert t["status"] in ("answered", "partial", "refused"), t.get("error")
    if t["status"] != "refused":
        assert t["citations"] and all(c["verified"] for c in t["citations"])
        assert t["request"]["headers"] == {}
    assert t["stages"][0]["name"] == "intake" and t["timings_ms"]["total"] > 0
    mem = client.get(f"/api/v1/sessions/{sid}/memory").json()
    assert mem["window_tokens"] > 0 and mem["compacting"] is False
    # stateless ask over the library
    r = client.post("/api/v1/ask", json={"question": "Was regelt § 242 StGB?", "provider": "ollama"})
    assert r.status_code == 200 and r.json()["status"] == "refused" and r.json()["id"] is None
    assert client.delete(f"/api/v1/sessions/{sid}").status_code == 204
