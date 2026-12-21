"""Shared fixtures.

- `repo`, `scripts`: throwaway git repos for the repo-level gate scripts.
- `make_settings` / `settings`: Settings from a temp copy of config/settings.yaml with fake secrets.
- `pg` (session): a throwaway database `footnote_test_<hex>` on the running Postgres, dropped at the end.
- `pg_settings`: Settings whose db points at that database (real Postgres credentials, fake master key).
- Markers: tests under tests/integration/ are `integration`, under tests/live/ are `live` (auto-applied).
  Integration tests skip when Postgres is unreachable (they fail instead when FOOTNOTE_REQUIRE_PG=1, as in CI);
  live tests skip unless FOOTNOTE_LIVE=1.
"""

from __future__ import annotations

import base64
import os
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
SETTINGS_YAML = ROOT / "config" / "settings.yaml"

# Fixed, obviously fake test secrets. Never real values.
TEST_MASTER_KEY = base64.b64encode(bytes(range(32))).decode()
TEST_ENV = {
    "POSTGRES_USER": "footnote_test_user",
    "POSTGRES_DB": "footnote_test_db",
    "POSTGRES_PASSWORD": "not-a-real-password",
    "FOOTNOTE_MASTER_KEY": TEST_MASTER_KEY,
}
SECRET_ENV_NAMES = (
    "POSTGRES_USER",
    "POSTGRES_DB",
    "POSTGRES_PASSWORD",
    "FOOTNOTE_MASTER_KEY",
    "NVIDIA_API_KEY",
)


# --- markers and auto-skips ------------------------------------------------------------------------


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """Mark by directory first, so `-m "not integration"` sees the markers."""
    integration_dir = ROOT / "tests" / "integration"
    live_dir = ROOT / "tests" / "live"
    for item in items:
        path = Path(str(item.fspath))
        if integration_dir in path.parents:
            item.add_marker(pytest.mark.integration)
        if live_dir in path.parents:
            item.add_marker(pytest.mark.live)


def pytest_runtest_setup(item):
    if "live" in item.keywords and os.environ.get("FOOTNOTE_LIVE") != "1":
        pytest.skip("live provider test: set FOOTNOTE_LIVE=1")
    if "integration" in item.keywords:
        _require_or_skip_pg()


def pytest_sessionstart(session):
    _real_settings()  # load real credentials before any test patches the environment


_PG_PROBE: dict[str, str | None] = {}
REQUIRE_PG_ENV = "FOOTNOTE_REQUIRE_PG"


def _require_or_skip_pg() -> None:
    """Postgres down: skip locally; fail when FOOTNOTE_REQUIRE_PG=1 (CI must never pass by skipping)."""
    reason = _pg_unreachable_reason()
    if not reason:
        return
    if os.environ.get(REQUIRE_PG_ENV) == "1":
        pytest.fail(f"{reason} ({REQUIRE_PG_ENV}=1)", pytrace=False)
    pytest.skip(reason)


_REAL: dict[str, Any] = {}


def _real_settings():
    """Repo settings with the real environment / .env (Postgres credentials). Never printed.

    Loaded once, at collection time, before any test patches the environment.
    """
    if "s" not in _REAL:
        from footnote.settings import DEFAULT_ENV_PATH, load_settings

        env = {k: v for k, v in os.environ.items() if k not in ("FOOTNOTE_SETTINGS", "FOOTNOTE_ENV_FILE")}
        _REAL["s"] = load_settings(SETTINGS_YAML, env_file=DEFAULT_ENV_PATH, environ=env)
    return _REAL["s"]


def _pg_unreachable_reason() -> str | None:
    if "reason" not in _PG_PROBE:
        import psycopg

        from footnote.settings import SettingsError

        try:
            with psycopg.connect(_real_settings().db_conninfo(), connect_timeout=2):
                pass
            _PG_PROBE["reason"] = None
        except (OSError, psycopg.Error, SettingsError) as exc:  # skip, naming the error type only
            _PG_PROBE["reason"] = f"Postgres unreachable ({type(exc).__name__}); run `make up`"
    return _PG_PROBE["reason"]


# --- gate-script fixtures --------------------------------------------------------------------------


@pytest.fixture
def repo(tmp_path):
    """Empty git repo; returns a helper object."""

    class Repo:
        path = tmp_path

        def write(self, rel: str, content: str) -> None:
            p = tmp_path / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")

        def commit(self, msg: str = "init") -> None:
            subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
            subprocess.run(
                ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", msg],
                cwd=tmp_path,
                check=True,
            )

        def run(self, cmd: list[str], env: dict | None = None):
            e = {
                k: v
                for k, v in os.environ.items()
                if k not in ("FORBIDDEN_PATTERNS", "PATTERNS_FILE", "FORBIDDEN_SKIP_REASON")
            }
            e.update(env or {})
            return subprocess.run(cmd, cwd=tmp_path, check=False, capture_output=True, text=True, env=e)

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return Repo()


@pytest.fixture
def scripts():
    return SCRIPTS


# --- settings fixtures -----------------------------------------------------------------------------


def _deep_merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


@pytest.fixture
def make_settings(tmp_path, monkeypatch):
    """Factory: make_settings(overrides=None, env=None) -> Settings (also what get_settings() returns).

    Writes a temp settings.yaml (repo copy deep-merged with `overrides`) and a temp .env (TEST_ENV updated
    with `env`), points FOOTNOTE_SETTINGS / FOOTNOTE_ENV_FILE at them and clears secret env vars.
    `paths.web_dist_dir` defaults to a missing temp dir, so a locally built web/dist (mounted at `/`) never
    changes which routes tests see; `probe.ingest_lock_path` and `gpu.lock_path` point at temp files; pass it in `overrides` to test the static mount.
    """
    from footnote.settings import get_settings, reset_settings

    def _make(overrides: dict[str, Any] | None = None, env: dict[str, str] | None = None):
        data = yaml.safe_load(SETTINGS_YAML.read_text(encoding="utf-8"))
        data = _deep_merge(data, {"paths": {"web_dist_dir": str(tmp_path / "no-web-dist")}})
        # Hermetic: a real runs/.ingest.lock (live ingest) must never pause probes in tests.
        data = _deep_merge(data, {"probe": {"ingest_lock_path": str(tmp_path / "no-ingest.lock")}})
        # Hermetic: a real runs/.gpu.lock held by a live eval or ingest must not make lock tests fail.
        data = _deep_merge(data, {"gpu": {"lock_path": str(tmp_path / "gpu.lock")}})
        data = _deep_merge(data, overrides or {})
        sp = tmp_path / f"settings-{uuid.uuid4().hex[:6]}.yaml"
        sp.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        ep = sp.with_suffix(".env")
        ep.write_text("".join(f"{k}={v}\n" for k, v in {**TEST_ENV, **(env or {})}.items()), encoding="utf-8")
        for name in SECRET_ENV_NAMES:
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("FOOTNOTE_SETTINGS", str(sp))
        monkeypatch.setenv("FOOTNOTE_ENV_FILE", str(ep))
        reset_settings()
        return get_settings()

    yield _make
    reset_settings()


@pytest.fixture
def settings(make_settings):
    """Repo settings with fake secrets (no real .env values)."""
    return make_settings()


# --- Postgres fixtures -----------------------------------------------------------------------------


@dataclass(frozen=True)
class PgDatabase:
    dbname: str
    conninfo: str  # contains the password: never print it

    def __repr__(self) -> str:
        return f"PgDatabase(dbname={self.dbname!r})"


@pytest.fixture(scope="session")
def pg():
    """A fresh database `footnote_test_<hex>` for the whole test session, dropped at the end."""
    _require_or_skip_pg()
    import psycopg
    from psycopg import sql

    s = _real_settings()
    name = f"footnote_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(s.db_conninfo(), autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield PgDatabase(dbname=name, conninfo=s.db_conninfo(dbname=name))
    finally:
        with psycopg.connect(s.db_conninfo(), autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def pg_settings(pg, make_settings):
    """Settings pointing at the throwaway database: real Postgres credentials, fake master key."""
    s = _real_settings().secrets
    env = {
        "POSTGRES_USER": s.postgres_user or "",
        "POSTGRES_PASSWORD": s.postgres_password.get_secret_value() if s.postgres_password else "",
        "POSTGRES_DB": pg.dbname,
    }
    return make_settings({"db": {"database": pg.dbname}}, env=env)
