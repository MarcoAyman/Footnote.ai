"""Forward-only SQL migrations: ``db/migrations/NNN_name.sql``, version ``NNN`` (plan 6).

Each file runs in its own transaction and is recorded in ``schema_migrations`` with its sha256. Re-running
applies nothing new; an applied file whose bytes changed, or a recorded version whose file is gone, raises
MigrationError. A session advisory lock serialises concurrent migrators (API + worker starting together).
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from pathlib import Path

import psycopg

_FILE_RE = re.compile(r"^(\d{3})_[a-z0-9_]+\.sql$")
_LOCK_KEY = 0x466F6F746E6F7465  # "Footnote"

_BOOTSTRAP = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now(), sha256 text NOT NULL)"
)


class MigrationError(Exception):
    """A migration cannot be applied safely. The message names versions only."""


def discover(migrations_dir: Path) -> list[tuple[str, Path, str]]:
    """(version, path, sha256) sorted by version. Unrecognised .sql names and duplicate versions are errors."""
    found: dict[str, tuple[str, Path, str]] = {}
    for path in sorted(Path(migrations_dir).glob("*.sql")):
        m = _FILE_RE.match(path.name)
        if not m:
            raise MigrationError(f"bad migration file name: {path.name}")
        version = m.group(1)
        if version in found:
            raise MigrationError(f"duplicate migration version {version}")
        found[version] = (version, path, hashlib.sha256(path.read_bytes()).hexdigest())
    return [found[v] for v in sorted(found)]


def migrate(conninfo: str | None = None, *, migrations_dir: Path | None = None) -> list[str]:
    """Apply pending migrations; returns the versions applied by this call ([] when up to date)."""
    from footnote.settings import get_settings

    if conninfo is None or migrations_dir is None:
        s = get_settings()
        conninfo = conninfo or s.db_conninfo()
        migrations_dir = migrations_dir or s.resolve(s.paths.migrations_dir)
    files = discover(migrations_dir)
    applied_now: list[str] = []
    with psycopg.connect(conninfo, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_KEY,))
        try:
            conn.execute(_BOOTSTRAP)
            recorded = dict(conn.execute("SELECT version, sha256 FROM schema_migrations").fetchall())
            on_disk = {v for v, _, _ in files}
            missing = sorted(set(recorded) - on_disk)
            if missing:
                raise MigrationError(f"applied migration file missing: {', '.join(missing)}")
            for version, path, sha in files:
                if version in recorded:
                    if recorded[version] != sha:
                        raise MigrationError(f"migration {version} changed after it was applied")
                    continue
                sql_text = path.read_text(encoding="utf-8")
                with conn.transaction():
                    conn.execute(sql_text)  # no parameters: multi-statement simple query
                    conn.execute(
                        "INSERT INTO schema_migrations (version, sha256) VALUES (%s, %s) "
                        "ON CONFLICT (version) DO NOTHING",
                        (version, sha),
                    )
                applied_now.append(version)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))
    return applied_now


def cli_migrate(args: argparse.Namespace) -> int:
    try:
        applied = migrate()
    except MigrationError as exc:
        print(f"footnote db migrate: {exc}", file=sys.stderr)
        return 1
    except (psycopg.Error, OSError) as exc:  # type name only: messages can carry connection details
        print(f"footnote db migrate: database error ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(f"migrations applied: {', '.join(applied)}" if applied else "migrations: up to date")
    return 0
