"""Fixtures for the P1a database tests (all integration: they need the running Postgres).

- `fresh_db`: an empty throwaway database of its own (conninfo), for migration tests.
- `migrated` (session): the shared `pg` database with all migrations applied.
- `db_settings`: settings pointing at `migrated`, with temp blobs dir and keystore; resets the pool and the
  key-manager singletons around each test. `pool`, `keys`, `conn` build on it.
"""

from __future__ import annotations

import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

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
        "db": {"database": migrated.dbname, "pool_min": 1, "pool_max": 4},
        "paths": {"blobs_dir": str(tmp_path / "blobs")},
        "crypto": {"keystore_path": str(tmp_path / "keystore" / "keys.sqlite")},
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
