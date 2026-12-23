"""Fixture: the throwaway database fixture works and is isolated."""

import psycopg


def test_pg_is_throwaway(pg):
    assert pg.dbname.startswith("footnote_test_")
    with psycopg.connect(pg.conninfo) as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == pg.dbname
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        assert conn.execute("SELECT '[1,2,3]'::vector <-> '[1,2,4]'::vector").fetchone()[0] == 1.0


def test_pg_settings_point_at_it(pg, pg_settings):
    assert pg_settings.db_name() == pg.dbname
    with psycopg.connect(pg_settings.db_conninfo()) as conn:
        assert conn.execute("SELECT current_database()").fetchone()[0] == pg.dbname
    pw = pg_settings.secrets.postgres_password.get_secret_value()
    assert pw not in repr(pg_settings) and pw not in str(pg_settings.public_dump())
