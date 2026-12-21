"""Fixtures for the answer integration tests: a migrated throwaway database, a temp keystore, and the synthetic
lease (data/samples) run through the real ingest stages up to `chunk` (CPU text lane, no models needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LEASE = ROOT / "data" / "samples" / "Mietvertrag_Mueller.pdf"


@pytest.fixture(scope="session")
def migrated(pg):
    from footnote.db.migrate import migrate

    migrate(pg.conninfo, migrations_dir=ROOT / "db" / "migrations")
    return pg


@pytest.fixture
def db_settings(migrated, pg_settings, make_settings, tmp_path):
    from footnote.crypto.keys import reset_key_manager
    from footnote.db.pool import close_pool

    sec = pg_settings.secrets
    env = {
        "POSTGRES_USER": sec.postgres_user or "",
        "POSTGRES_PASSWORD": sec.postgres_password.get_secret_value() if sec.postgres_password else "",
        "POSTGRES_DB": migrated.dbname,
    }
    overrides = {
        "db": {"database": migrated.dbname, "pool_min": 1, "pool_max": 2},
        "paths": {"runs_dir": str(tmp_path / "runs"), "shm_dir": str(tmp_path / "shm")},
        "crypto": {"keystore_path": str(tmp_path / "keys.sqlite")},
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
def lease_stages(db_settings, tmp_path):
    """{4: TreeResult, 5: ChunkResult} of the synthetic lease from the real stages."""
    from footnote.ingest import model as m
    from footnote.ingest import pipeline as p
    from footnote.ingest.tmp import shm_workdir

    doc = p.adhoc_doc(LEASE, db_settings)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    sink = p.FileSink(run_dir, doc.source, db_settings)
    with shm_workdir("answer-it") as wd:
        ctx = m.DocContext(
            source=doc.source,
            pdf=doc.path.read_bytes(),
            pdf_path=doc.path,
            workdir=wd,
            settings=db_settings,
            job="answer-it",
            run_dir=run_dir,
        )
        out = p.run_document(ctx, sink, config="answer-it", until="chunk")
    assert out.status != "failed", f"{out.failed_stage}:{out.error_code}"
    return {s.index: sink._read(s) for s in m.DOC_STAGES if s.index in (4, 5)}
