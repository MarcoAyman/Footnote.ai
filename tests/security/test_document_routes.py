"""Document and library routes (plan 4.5, 11.5): session scoping, guard headers, size and type limits, no clear text.

Needs the running Postgres (the routes read and write real rows), so every test skips without it.
"""

from __future__ import annotations

import io
import logging
import tempfile
import uuid
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient

from footnote.api.app import create_app

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1:8040"
CSRF = {"X-Footnote-Client": "1"}


def make_pdf(pages: int = 1, trailer: bytes = b"") -> bytes:
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(595, 842)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue() + trailer


@pytest.fixture(scope="module")
def migrated_pg(pg):
    from footnote.db.migrate import migrate

    migrate(pg.conninfo, migrations_dir=ROOT / "db" / "migrations")
    return pg


@pytest.fixture(scope="session")
def shared_keystore(tmp_path_factory):
    """One keystore for the whole session: library rows left by earlier tests stay decryptable."""
    return tmp_path_factory.mktemp("keystore") / "keys.sqlite"


@pytest.fixture
def env(migrated_pg, pg_settings, make_settings, tmp_path, shared_keystore):
    from footnote.crypto.keys import get_key_manager, reset_key_manager
    from footnote.db.pool import close_pool

    sec = pg_settings.secrets
    secrets = {
        "POSTGRES_USER": sec.postgres_user or "",
        "POSTGRES_PASSWORD": sec.postgres_password.get_secret_value() if sec.postgres_password else "",
        "POSTGRES_DB": migrated_pg.dbname,
    }

    def build(extra: dict | None = None):
        close_pool()
        reset_key_manager()
        over = {
            "db": {"database": migrated_pg.dbname, "pool_min": 1, "pool_max": 4},
            "paths": {
                "blobs_dir": str(tmp_path / "blobs"),
                "runs_dir": str(tmp_path / "runs"),
                "atlas_dir": str(tmp_path / "atlas"),
            },
            "crypto": {"keystore_path": str(shared_keystore)},
        }
        for k, v in (extra or {}).items():
            over.setdefault(k, {}).update(v)
        s = make_settings(over, env=secrets)
        from footnote.db.pool import connection

        with connection() as conn:  # library rows of other test modules were sealed under another keystore
            conn.execute("DELETE FROM documents WHERE scope = 'library'")
        return s, TestClient(create_app(s), base_url=f"http://{HOST}", headers=CSRF), get_key_manager()

    yield build
    close_pool()
    reset_key_manager()


def new_session(keys) -> uuid.UUID:
    from footnote.db.pool import connection
    from footnote.db.repos import sessions

    with connection() as conn:
        return sessions.create(conn, keys=keys, title="t").id


def upload(client, sid, data: bytes, name="a.pdf", headers=None, ctype="application/pdf"):
    return client.post(
        f"/api/v1/sessions/{sid}/documents", files={"file": (name, data, ctype)}, headers=headers
    )


def test_upload_lists_and_cross_session_is_404(env):
    _s, client, keys = env()
    a, b = new_session(keys), new_session(keys)
    r = upload(client, a, make_pdf())
    assert r.status_code == 202
    did = r.json()["id"]
    assert r.json()["status"] == "queued" and r.json()["scope"] == "session" and r.json()["name"] == "a.pdf"
    from footnote.crypto.blobs import blob_path

    assert blob_path(uuid.UUID(did)).is_file()
    assert [d["id"] for d in client.get(f"/api/v1/sessions/{a}/documents").json()["documents"]] == [did]
    assert client.get(f"/api/v1/sessions/{b}/documents").json()["documents"] == []
    assert client.get(f"/api/v1/documents/{did}", params={"session_id": str(a)}).status_code == 200
    for url, kw in [
        (f"/api/v1/documents/{did}", {"params": {"session_id": str(b)}}),
        (f"/api/v1/documents/{did}", {}),
        (f"/api/v1/documents/{did}/trace", {"params": {"session_id": str(b)}}),
        (f"/api/v1/documents/{did}/trace", {}),
    ]:
        assert client.get(url, **kw).status_code == 404, url
    assert client.delete(f"/api/v1/sessions/{b}/documents/{did}").status_code == 404
    assert (
        client.post(f"/api/v1/sessions/{b}/documents/attach", json={"document_ids": [did]}).status_code == 404
    )
    tr = client.get(f"/api/v1/documents/{did}/trace", params={"session_id": str(a)})
    assert tr.status_code == 200 and tr.headers["cache-control"] == "no-store"
    assert tr.json()["subject"] == "ingest" and tr.json()["stages"] == []
    assert client.delete(f"/api/v1/sessions/{a}/documents/{did}").status_code == 204
    assert not blob_path(uuid.UUID(did)).exists()
    assert client.get(f"/api/v1/documents/{did}", params={"session_id": str(a)}).status_code == 404


def test_library_attach_detach_and_trace(env):
    from footnote.db.pool import connection
    from footnote.db.repos import documents

    _s, client, keys = env()
    sid, other = new_session(keys), new_session(keys)
    with connection() as conn:
        lib = documents.insert_library(
            conn, keys=keys, file_bytes=uuid.uuid4().bytes, name="L.pdf", title="Gesetz", ingest_run_id=None
        )
    lid = str(lib.id)
    assert lid in [d["id"] for d in client.get("/api/v1/library").json()["documents"]]
    assert client.get(f"/api/v1/documents/{lid}").status_code == 200  # library: no session needed
    r = client.post(f"/api/v1/sessions/{sid}/documents/attach", json={"document_ids": [lid]})
    assert r.status_code == 200 and r.json()["documents"][0]["title"] == "Gesetz"
    assert [d["id"] for d in client.get(f"/api/v1/sessions/{sid}/documents").json()["documents"]] == [lid]
    assert client.get(f"/api/v1/sessions/{other}/documents").json()["documents"] == []
    assert client.get(f"/api/v1/documents/{lid}/trace").json()["stages"] == []
    ghost = str(uuid.uuid4())
    assert (
        client.post(f"/api/v1/sessions/{sid}/documents/attach", json={"document_ids": [ghost]}).status_code
        == 404
    )
    assert client.delete(f"/api/v1/sessions/{other}/documents/{lid}").status_code == 404
    assert client.delete(f"/api/v1/sessions/{sid}/documents/{lid}").status_code == 204
    assert client.get(f"/api/v1/sessions/{sid}/documents").json()["documents"] == []


def test_library_trace_reads_the_run_files(env, tmp_path):
    from footnote.db.pool import connection
    from footnote.db.repos import documents
    from footnote.runs.canonical import write_json
    from footnote.types import StageRecord

    _s, client, keys = env()
    run = "20261221-100000_ingest_abcd1234"
    with connection() as conn:
        lib = documents.insert_library(
            conn, keys=keys, file_bytes=uuid.uuid4().bytes, name="L.pdf", ingest_run_id=run
        )
    for i, name in ((2, "convert"), (1, "triage")):
        write_json(
            tmp_path / "runs" / run / "docs" / str(lib.id) / f"stage{i}.json",
            StageRecord(index=i, name=name, status="ok", started_at="2026-12-21T10:00:00Z", ms=5),
        )
    r = client.get(f"/api/v1/documents/{lib.id}/trace")
    assert [x["name"] for x in r.json()["stages"]] == ["triage", "convert"]
    assert r.headers["cache-control"] == "no-store"


def test_guard_headers_and_limits(env):
    s, client, keys = env({"api": {"max_upload_bytes": 20000}, "ingest": {"max_pages": 2}})
    sid = new_session(keys)
    url = f"/api/v1/sessions/{sid}/documents"
    files = {"file": ("a.pdf", make_pdf(), "application/pdf")}
    assert client.post(url, files=files, headers={"X-Footnote-Client": ""}).status_code == 403
    bare = TestClient(create_app(s), base_url=f"http://{HOST}")  # no CSRF header at all
    assert bare.post(url, files=files).status_code == 403
    assert client.post(url, files=files, headers={"Origin": "http://evil.example"}).status_code == 403
    assert upload(client, sid, b"not a pdf at all").status_code == 415
    assert upload(client, sid, make_pdf(trailer=b"0" * 40000)).status_code == 413
    assert upload(client, sid, make_pdf(pages=3)).status_code == 413  # more pages than ingest.max_pages
    assert upload(client, sid, make_pdf(pages=2)).status_code == 202
    assert upload(client, uuid.uuid4(), make_pdf()).status_code == 404  # unknown session


def test_deleting_session_is_409(env):
    from footnote.db.pool import connection
    from footnote.db.repos import sessions
    from footnote.types import SessionStatus

    _s, client, keys = env()
    sid = new_session(keys)
    with connection() as conn:
        sessions.set_status(conn, sid, SessionStatus.DELETING)
    assert upload(client, sid, make_pdf()).status_code == 409
    assert client.get(f"/api/v1/sessions/{sid}/documents").status_code == 409


def test_atlas_404_then_bytes(env, tmp_path):
    _s, client, _keys = env()
    assert client.get("/api/v1/library/atlas").status_code == 404
    (tmp_path / "atlas").mkdir()
    (tmp_path / "atlas" / "atlas.bin").write_bytes(b"FNAT\x00\x00\x00\x00")
    r = client.get("/api/v1/library/atlas")
    assert r.status_code == 200 and r.content == b"FNAT\x00\x00\x00\x00"
    assert r.headers["content-type"] == "application/octet-stream"


def test_canary_in_upload_never_in_clear(env, tmp_path, monkeypatch, caplog):
    from psycopg import sql

    from footnote.db.pool import connection

    _s, client, keys = env()
    canary = f"KANARIE-{uuid.uuid4().hex}-Kuendigung"
    spool = tmp_path / "systmp"
    spool.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(spool))  # where Starlette's spool would roll over to
    sid = new_session(keys)
    big = make_pdf(trailer=b"\n%" + canary.encode() + b" " + b"x" * (3 * 1024 * 1024))  # > 1 MB part
    caplog.set_level(logging.DEBUG)
    r = upload(client, sid, big, name=f"{canary}.pdf")
    assert r.status_code == 202 and canary not in r.text.replace(f"{canary}.pdf", "")
    assert list(spool.iterdir()) == []  # the clear upload never touched the system temp dir
    bad = upload(client, sid, b"x" * 10 + canary.encode())
    assert bad.status_code == 415 and canary not in bad.text
    hex_canary = canary.encode().hex()
    with connection() as conn:
        for t in [x[0] for x in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]:
            for (row,) in conn.execute(
                sql.SQL("SELECT row_to_json(x)::text FROM {} x").format(sql.Identifier(t))
            ):
                assert canary not in row and hex_canary not in row, t
    from footnote.crypto.blobs import blob_path

    assert canary.encode() not in blob_path(uuid.UUID(r.json()["id"])).read_bytes()
    assert canary not in caplog.text


def test_library_carries_licence_fields(env):
    from footnote.db.pool import connection
    from footnote.db.repos import documents

    _s, client, keys = env()
    with connection() as conn:
        lib = documents.insert_library(
            conn,
            keys=keys,
            file_bytes=uuid.uuid4().bytes,
            name="A01_bgb.pdf",
            title="BGB",
            ingest_run_id=None,
        )
    d = next(x for x in client.get("/api/v1/library").json()["documents"] if x["id"] == str(lib.id))
    assert d["redistributable"] == "yes" and d["licence"] and d["source_url"].startswith("https://")
