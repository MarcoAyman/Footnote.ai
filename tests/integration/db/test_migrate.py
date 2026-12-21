"""db/migrate.py + migration 001: idempotent, tamper-evident, schema as plan section 6."""

import shutil
import uuid
from pathlib import Path

import psycopg
import pytest

from footnote.db.migrate import MigrationError, cli_migrate, discover, migrate
from footnote.types import DocumentStatus, JobState, Provider, RefusalReason, SessionStatus, TurnStatus

MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"

TABLES = {
    "schema_migrations",
    "sessions",
    "documents",
    "session_documents",
    "pages",
    "chunks",
    "turns",
    "notes",
    "traces",
    "jobs",
    "runs",
}


def test_applies_once_then_nothing(fresh_db):
    found = discover(MIGRATIONS)
    assert migrate(fresh_db, migrations_dir=MIGRATIONS) == [v for v, _, _ in found]
    assert migrate(fresh_db, migrations_dir=MIGRATIONS) == []
    with psycopg.connect(fresh_db) as c:
        rows = c.execute("SELECT version, sha256 FROM schema_migrations ORDER BY version").fetchall()
        assert rows == [(v, sha) for v, _, sha in found]
        tables = {r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
        assert tables == TABLES


def test_edited_applied_file_is_refused(fresh_db, tmp_path):
    migrate(fresh_db, migrations_dir=MIGRATIONS)
    edited = tmp_path / "m"
    shutil.copytree(MIGRATIONS, edited)
    f = edited / "001_init.sql"
    f.write_text(f.read_text() + "\n-- edited\n")
    with pytest.raises(MigrationError, match="001"):
        migrate(fresh_db, migrations_dir=edited)


def test_missing_applied_file_is_refused(fresh_db, tmp_path):
    migrate(fresh_db, migrations_dir=MIGRATIONS)
    (tmp_path / "empty").mkdir()
    with pytest.raises(MigrationError, match="missing"):
        migrate(fresh_db, migrations_dir=tmp_path / "empty")


def test_failed_migration_rolls_back(fresh_db, tmp_path):
    d = tmp_path / "m"
    shutil.copytree(MIGRATIONS, d)
    (d / "099_broken.sql").write_text("CREATE TABLE half_done (id int);\nSELECT nonsense_fn();\n")
    with pytest.raises(psycopg.Error):
        migrate(fresh_db, migrations_dir=d)
    with psycopg.connect(fresh_db) as c:
        versions = [r[0] for r in c.execute("SELECT version FROM schema_migrations ORDER BY version")]
        assert versions == [v for v, _, _ in discover(MIGRATIONS)]
        assert c.execute("SELECT to_regclass('half_done')").fetchone()[0] is None


def test_bad_file_name(tmp_path):
    (tmp_path / "1_init.sql").write_text("")
    with pytest.raises(MigrationError):
        discover(tmp_path)


def test_cli_migrate_uses_settings(fresh_db, pg_settings, make_settings, capsys):
    dbname = psycopg.conninfo.conninfo_to_dict(fresh_db)["dbname"]
    sec = pg_settings.secrets
    make_settings(
        {"db": {"database": dbname}},
        env={
            "POSTGRES_USER": sec.postgres_user,
            "POSTGRES_PASSWORD": sec.postgres_password.get_secret_value(),
            "POSTGRES_DB": dbname,
        },
    )
    assert cli_migrate(None) == 0
    assert "001" in capsys.readouterr().out
    assert cli_migrate(None) == 0
    out = capsys.readouterr()
    assert "up to date" in out.out
    assert sec.postgres_password.get_secret_value() not in out.out + out.err


def _checks(c, table):
    rows = c.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'c'",
        (table,),
    ).fetchall()
    return " ".join(r[0] for r in rows)


def test_check_constraints_use_the_shared_enums(migrated):
    with psycopg.connect(migrated.conninfo) as c:
        for table, enum in [
            ("sessions", SessionStatus),
            ("sessions", Provider),
            ("turns", Provider),
            ("documents", DocumentStatus),
            ("turns", TurnStatus),
            ("turns", RefusalReason),
            ("jobs", JobState),
        ]:
            defs = _checks(c, table)
            for member in enum:
                assert f"'{member.value}'" in defs, (table, member)


def test_schema_details(migrated):
    with psycopg.connect(migrated.conninfo) as c:
        idx = {
            r[0]: r[1]
            for r in c.execute("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname='public'")
        }
        assert "USING gin (ref_laws)" in idx["chunks_ref_laws_gin"]
        assert not any("hnsw" in d.lower() or "ivfflat" in d.lower() for d in idx.values())  # D2
        assert "(session_id, seq)" in idx["turns_session_seq_key"]
        assert "(state, id)" in idx["jobs_state_idx"]
        typ = c.execute(
            "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
            "WHERE attrelid = 'chunks'::regclass AND attname = 'embedding'"
        ).fetchone()[0]
        assert typ == "vector(1024)"
        cascades = c.execute(
            "SELECT conrelid::regclass::text, confdeltype FROM pg_constraint WHERE contype = 'f'"
        ).fetchall()
        assert cascades and all(d == "c" for _, d in cascades)
        assert {t for t, _ in cascades} >= {"documents", "session_documents", "pages", "chunks", "turns"} | {
            "notes",
            "traces",
            "jobs",
        }


def test_scope_check(migrated):
    with psycopg.connect(migrated.conninfo) as c:
        sid = uuid.uuid4()
        c.execute(
            "INSERT INTO sessions (id, title_enc, key_id) VALUES (%s, %s, %s)",
            (sid, b"\x01" + b"0" * 28, "k"),
        )
        ins = "INSERT INTO documents (id, scope, session_id, key_id, name_enc, file_hmac, sha256) "
        ins += "VALUES (%s, %s, %s, 'k', '\\x01', 'h', %s)"
        for scope, session, sha in [
            ("library", sid, "a" * 64),
            ("session", None, None),
            ("session", sid, "a" * 64),
        ]:
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(ins, (uuid.uuid4(), scope, session, sha))
        c.execute(ins, (uuid.uuid4(), "library", None, "a" * 64))
        c.execute(ins, (uuid.uuid4(), "session", sid, None))
        c.rollback()
