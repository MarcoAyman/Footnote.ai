"""Fixtures for the API integration tests: throwaway database, TestClient with the CSRF header, keys."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from footnote.api.app import create_app

ROOT = Path(__file__).resolve().parents[3]
HOST = "127.0.0.1:8040"
CSRF = {"X-Footnote-Client": "1"}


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
            conn.execute("DELETE FROM sessions")
        return s, TestClient(create_app(s), base_url=f"http://{HOST}", headers=CSRF), get_key_manager()

    yield build
    close_pool()
    reset_key_manager()
