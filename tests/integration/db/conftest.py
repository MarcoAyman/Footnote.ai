"""Fixtures for the P1a database tests (all integration: they need the running Postgres).

- `fresh_db`: an empty throwaway database of its own (conninfo), for migration tests.
- `migrated` (session): the shared `pg` database with all migrations applied.
- `db_settings`: settings pointing at `migrated`, a temp blobs dir and the session-wide keystore; resets the pool and the
  key-manager singletons around each test. `pool`, `keys`, `conn` build on it.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from footnote.crypto.cipher import CryptoError
from footnote.db.repos import documents, jobs

ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS = ROOT / "db" / "migrations"


@pytest.fixture
def fresh_db(pg):
    name = f"footnote_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(pg.conninfo, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield make_conninfo(**{**conninfo_to_dict(pg.conninfo), "dbname": name})
    finally:
        with psycopg.connect(pg.conninfo, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture(scope="session")
def migrated(pg):
    from footnote.db.migrate import migrate

    migrate(pg.conninfo, migrations_dir=MIGRATIONS)
    return pg


@pytest.fixture(scope="session")
def shared_keystore(tmp_path_factory):
    """One keystore for all DB tests: rows in the shared database stay decryptable across tests."""
    return tmp_path_factory.mktemp("keystore") / "keys.sqlite"


@pytest.fixture
def db_settings(migrated, pg_settings, make_settings, tmp_path, shared_keystore):
    from footnote.crypto.keys import reset_key_manager
    from footnote.db.pool import close_pool

    sec = pg_settings.secrets
    env = {
        "POSTGRES_USER": sec.postgres_user or "",
        "POSTGRES_PASSWORD": sec.postgres_password.get_secret_value() if sec.postgres_password else "",
        "POSTGRES_DB": migrated.dbname,
    }
    overrides = {
        "db": {"database": migrated.dbname, "pool_min": 1, "pool_max": 4},
        "paths": {"blobs_dir": str(tmp_path / "blobs")},
        "crypto": {"keystore_path": str(shared_keystore)},
    }
    close_pool()
    reset_key_manager()
    settings = make_settings(overrides, env=env)
    yield settings
    close_pool()
    reset_key_manager()


@pytest.fixture
def pool(db_settings):
    from footnote.db.pool import get_pool

    return get_pool()


@pytest.fixture
def keys(db_settings):
    from footnote.crypto.keys import get_key_manager

    return get_key_manager()


@pytest.fixture
def conn(pool):
    with pool.connection() as c:
        yield c


# --- a session with every encrypted column filled, and a full-table scanner -----------------------

ENC_COLUMNS = {
    ("sessions", "title_enc"),
    ("documents", "name_enc"),
    ("documents", "title_enc"),
    ("documents", "case_no_enc"),
    ("pages", "text_enc"),
    ("chunks", "text_enc"),
    ("chunks", "trail_enc"),
    ("turns", "question_enc"),
    ("turns", "rewrite_enc"),
    ("turns", "answer_enc"),
    ("turns", "citations_enc"),
    ("turns", "reasoning_enc"),
    ("notes", "note_enc"),
    ("traces", "payload_enc"),
}


def build_full_session(conn, keys, text: str) -> dict:
    """Session + upload (blob, pages, chunks, jobs, traces) + finished turn + note + an attached library doc.

    `text` goes into every encrypted column (ENC_COLUMNS) and the blob. Returns the ids.
    """
    import os

    import numpy as np

    from footnote.crypto.blobs import write_blob
    from footnote.db.repos import chunks, documents, jobs, notes, sessions, traces, turns
    from footnote.db.repos.chunks import ChunkIn
    from footnote.db.repos.documents import PageIn
    from footnote.types import Provider, TurnStatus

    s = sessions.create(conn, keys=keys, title=f"{text} title")
    dek = keys.dek(s.key_id)
    lib = documents.insert_library(
        conn, keys=keys, file_bytes=os.urandom(32), name=f"{text} lib", title=f"{text} t", case_no=f"{text} c"
    )
    documents.attach(conn, s.id, lib.id)
    up = documents.insert_upload(
        conn, keys=keys, session_id=s.id, file_bytes=b"%PDF " + text.encode(), name=text
    )
    documents.set_metadata(conn, up.id, keys=keys, title=f"{text} title", case_no=f"{text} case", pages=1)
    blob = write_blob(dek, up.id, b"%PDF " + text.encode())
    documents.insert_pages(conn, dek=dek, document_id=up.id, pages=[PageIn(1, "text", f"{text} page")])
    vec = np.ones(1024, dtype=np.float32)
    chunks.insert_many(
        conn,
        dek=dek,
        document_id=up.id,
        rows=[
            ChunkIn(
                0, "leaf", "generic", f"{text} chunk", 1, 1, 0, 10, 3, trail=f"{text} trail", embedding=vec
            )
        ],
    )
    t = turns.create(
        conn, keys=keys, session_id=s.id, question=f"{text} q", provider=Provider.OLLAMA, rewrite=f"{text} r"
    )
    turns.finish(
        conn,
        t.id,
        keys=keys,
        status=TurnStatus.ANSWERED,
        answer=f"{text} a",
        citations=[{"quote": text}],
        reasoning=f"{text} why",
    )
    notes.insert(conn, keys=keys, turn_id=t.id, session_id=s.id, note=f"{text} note")
    tr1 = traces.insert(
        conn,
        dek=dek,
        subject="turn",
        subject_id=t.id,
        stage=0,
        name="answer",
        status="ok",
        payload={"x": text},
        session_id=s.id,
    )
    tr2 = traces.insert(
        conn,
        dek=dek,
        subject="ingest",
        subject_id=up.id,
        stage=0,
        name="parse",
        status="ok",
        payload={"x": text},
        session_id=s.id,
    )
    j_queued = jobs.enqueue(conn, kind="ingest", document_id=up.id)
    return {
        "session_id": s.id,
        "key_id": s.key_id,
        "library_id": lib.id,
        "upload_id": up.id,
        "turn_id": t.id,
        "trace_ids": [tr1.id, tr2.id],
        "job_ids": [j_queued],
        "blob": blob,
    }


def scan_all_tables(conn) -> dict[str, list[str]]:
    """Every row of every public table as JSON text."""
    tables = [
        r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1")
    ]
    return {
        t: [
            r[0]
            for r in conn.execute(sql.SQL("SELECT row_to_json(x)::text FROM {} x").format(sql.Identifier(t)))
        ]
        for t in tables
    }


@pytest.fixture
def full_session():
    return build_full_session


@pytest.fixture
def scan():
    return scan_all_tables


def _needles(info):
    return [
        str(info["session_id"]),
        str(info["upload_id"]),
        str(info["turn_id"]),
        info["key_id"],
        *(str(t) for t in info["trace_ids"]),
    ]


def _assert_gone(pool, keys, info, scan):
    with pool.connection() as c:
        dump = scan(c)
        for table, rows in dump.items():
            for row in rows:
                for needle in _needles(info):
                    assert needle not in row, f"{table} still references the session"
        assert jobs.get(c, info["job_ids"][0]) is None
        lib = documents.get(c, info["library_id"], keys=keys)
        assert lib is not None  # library documents are shared: never deleted with a session
    assert keys.keystore.get(info["key_id"]) is None
    assert info["key_id"] not in keys.keystore.key_ids()
    assert info["key_id"].encode() not in keys.keystore.path.read_bytes()
    assert not keys.cached(info["key_id"])
    with pytest.raises(CryptoError):
        keys.dek(info["key_id"])
    assert not info["blob"].exists()


@pytest.fixture
def assert_gone():
    """assert_gone(pool, keys, info, scan): no table row, keystore entry, cache entry or blob is left."""
    return _assert_gone
