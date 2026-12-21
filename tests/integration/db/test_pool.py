"""db/pool.py: singleton pool, commit/rollback, pgvector registration, ping never raises."""

import numpy as np
import pytest

from footnote.db import pool as pool_mod


def test_singleton_commit_rollback_and_vector(db_settings):
    p = pool_mod.get_pool()
    assert p is pool_mod.get_pool()
    with pool_mod.connection() as c:
        c.execute("CREATE TEMP TABLE IF NOT EXISTS t_pool (v int)")  # temp: harmless on the shared DB
        got = c.execute("SELECT '[1,2,3]'::vector").fetchone()[0]
        assert np.asarray(got.to_numpy()).tolist() == [1.0, 2.0, 3.0]
    with pytest.raises(RuntimeError), pool_mod.connection() as c:
        c.execute("SELECT 1")
        raise RuntimeError("boom")
    assert pool_mod.ping() is True


def test_ping_false_when_unreachable(make_settings):
    pool_mod.close_pool()
    make_settings({"db": {"port": 1, "connect_timeout_s": 1}})
    try:
        assert pool_mod.ping(timeout_s=0.5) is False
    finally:
        pool_mod.close_pool()


def test_ping_false_without_credentials(make_settings):
    pool_mod.close_pool()
    make_settings(env={"POSTGRES_PASSWORD": ""})
    try:
        assert pool_mod.ping(timeout_s=0.5) is False
    finally:
        pool_mod.close_pool()


def test_pool_without_vector_extension(fresh_db):
    p = pool_mod.create_pool(fresh_db, 1, 1)
    try:
        with p.connection() as c:
            assert c.execute("SELECT 1").fetchone()[0] == 1
    finally:
        p.close()
