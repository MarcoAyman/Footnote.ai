"""Fixtures for the P2-C store / worker tests (integration: they need the running Postgres).

`db_settings` points the app at the throwaway database with all migrations applied, a temp blobs dir and a
temp keystore. `artefacts(text)` builds synthetic tree / metadata / embed artefacts whose page text, chunk text,
trail and title all hold `text` (the canary), with word boxes on page 1.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import numpy as np
import pytest

from footnote.ingest import model as m

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="session")
def migrated(pg):
    from footnote.db.migrate import migrate

    migrate(pg.conninfo, migrations_dir=ROOT / "db" / "migrations")
    return pg


@pytest.fixture(scope="session")
def shared_keystore(tmp_path_factory):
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
        "paths": {
            "blobs_dir": str(tmp_path / "blobs"),
            "runs_dir": str(tmp_path / "runs"),
            "shm_dir": str(tmp_path / "shm"),
            "atlas_dir": str(tmp_path / "atlas"),
        },
        "crypto": {"keystore_path": str(shared_keystore)},
    }
    (tmp_path / "shm").mkdir()
    close_pool()
    reset_key_manager()
    settings = make_settings(overrides, env=env)
    yield settings
    close_pool()
    reset_key_manager()


@pytest.fixture
def keys(db_settings):
    from footnote.crypto.keys import get_key_manager

    return get_key_manager()


@pytest.fixture
def pool(db_settings):
    from footnote.db.pool import get_pool

    return get_pool()


def build_artefacts(text: str, *, dims: int = 1024, leaves: int = 2):
    """(tree, meta, emb): two pages, `leaves` leaf chunks + one parent, word boxes on page 1."""
    page1 = f"§ 1 Mietzeit {text}"
    page2 = f"Zweite Seite {text}"
    words, pos = [], 0
    for w in page1.split(" "):
        words.append(
            m.WordBox(start=pos, end=pos + len(w), box=(pos * 6.0, 10.0, pos * 6.0 + len(w) * 6.0, 20.0))
        )
        pos += len(w) + 1
    els = [
        m.Element(
            page=1,
            order=0,
            kind=m.ElementKind.TEXT,
            text=page1,
            bbox=(0, 0, 100, 20),
            lane=m.Lane.TEXT,
            words=words,
        ),
        m.Element(
            page=2, order=0, kind=m.ElementKind.TEXT, text=page2, bbox=(0, 0, 100, 20), lane=m.Lane.TEXT
        ),
    ]
    geoms = [
        m.PageGeom(page=1, width=595.0, height=842.0, lane=m.Lane.TEXT),
        m.PageGeom(page=2, width=595.0, height=842.0, lane=m.Lane.TEXT),
    ]
    norm = m.NormaliseResult(pages=geoms, elements=els, printed_pages={1: "1", 2: "2"})
    doc = m.assemble(norm)
    tree = m.TreeResult(doc=doc, nodes=[], family=m.Family.F11, language="de", numbered=False)
    n = len(doc.text)
    chunks = [
        m.Chunk(
            ordinal=0,
            level="parent",
            kind=m.ChunkKind.SECTION_PARENT,
            text=doc.text,
            trail=[f"Titel {text}"],
            char_start=0,
            char_end=n,
            page_start=1,
            page_end=2,
            tokens=9,
        )
    ]
    cut = doc.page_map.spans[0].char_end
    spans = [(0, cut), (cut + 1, n)][:leaves]
    for i, (a, b) in enumerate(spans, start=1):
        chunks.append(
            m.Chunk(
                ordinal=i,
                level="leaf",
                kind=m.ChunkKind.PROSE,
                parent_ordinal=0,
                text=doc.text[a:b],
                trail=[f"Titel {text}", f"Abschnitt {i}"],
                char_start=a,
                char_end=b,
                page_start=doc.page_map.page_of(a),
                page_end=doc.page_map.page_of(b - 1),
                tokens=5,
                anchors=m.Anchors(section=str(i), label=f"§ {i}"),
                ref_laws=["BGB"],
                flags=["split"],
            )
        )
    meta = m.MetadataResult(
        meta=m.DocMeta(
            title=f"Vertrag {text}",
            family=m.Family.F11,
            doc_kind="contract",
            language="de",
            case_no=f"Az {text}",
            pages=2,
        ),
        chunks=chunks,
        probe=m.ProbeResult(applies=False),
    )
    leaf_ords = [c.ordinal for c in chunks if c.level == "leaf"]
    rng = np.random.default_rng(1)
    vec = rng.normal(size=(len(leaf_ords), dims)).astype(np.float32)
    vec /= np.linalg.norm(vec, axis=1, keepdims=True)
    emb = m.EmbedResult(model="qwen3-embedding:0.6b", digest="d" * 64, ordinals=leaf_ords, vectors=vec)
    return tree, meta, emb


@pytest.fixture
def artefacts():
    return build_artefacts


def library_ctx(settings, tmp_path, pdf: bytes, *, run: str = "20261221-100000_ingest_abcd1234", **kw):
    import hashlib

    sha = hashlib.sha256(pdf).hexdigest()
    from footnote.types import library_document_id

    src = m.DocSource(
        document_id=str(library_document_id(sha)),
        scope="library",
        name="lib.pdf",
        sha256=sha,
        bytes=len(pdf),
        doc_key="Z01",
        title="Manifest Titel",
        family=m.Family.F11,
        **kw,
    )
    run_dir = tmp_path / "runs" / run
    run_dir.mkdir(parents=True, exist_ok=True)
    return m.DocContext(
        source=src,
        pdf=pdf,
        pdf_path=tmp_path / "lib.pdf",
        workdir=tmp_path,
        settings=settings,
        job="z01-test",
        run_dir=run_dir,
    )


@pytest.fixture
def lib_ctx(db_settings, tmp_path):
    def make(pdf: bytes | None = None, **kw):
        return library_ctx(db_settings, tmp_path, pdf or (b"%PDF-1.4 " + uuid.uuid4().bytes), **kw)

    return make


@pytest.fixture
def scan_tables():
    from psycopg import sql

    def scan(conn):
        tables = [r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
        return {
            t: [
                r[0]
                for r in conn.execute(
                    sql.SQL("SELECT row_to_json(x)::text FROM {} x").format(sql.Identifier(t))
                )
            ]
            for t in tables
        }

    return scan
