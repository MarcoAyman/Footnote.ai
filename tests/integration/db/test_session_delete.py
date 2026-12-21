"""db/session_delete.py (plan 9.3): after delete nothing of the session is left anywhere."""

from footnote.db import session_delete
from footnote.db.repos import documents, jobs, sessions
from footnote.db.session_delete import delete_session, register_evictor, unregister_evictor
from footnote.types import JobState


def test_delete_leaves_nothing(pool, keys, full_session, scan, assert_gone):
    with pool.connection() as c:
        info = full_session(c, keys, "geheim")
        assert documents.ids_in_scope(c, info["session_id"]) == {info["upload_id"], info["library_id"]}
    wrapped = keys.keystore.get(info["key_id"])[1]
    assert info["blob"].exists()
    calls = []

    def evictor(sid, key_id):
        with pool.connection() as c:  # step 1 is committed before the evictors run
            calls.append((sid, key_id, sessions.is_deleting(c, sid), keys.keystore.get(key_id) is not None))

    register_evictor(evictor)
    try:
        assert delete_session(info["session_id"], pool=pool, keys=keys) is True
    finally:
        unregister_evictor(evictor)
    assert calls == [(info["session_id"], info["key_id"], True, True)]  # before the key is destroyed
    assert_gone(pool, keys, info, scan)
    assert wrapped not in keys.keystore.path.read_bytes()  # secure_delete zeroed the page
    assert delete_session(info["session_id"], pool=pool, keys=keys) is False


def test_jobs_are_cancelled_before_the_key_goes(pool, keys, full_session, monkeypatch):
    with pool.connection() as c:
        info = full_session(c, keys, "jobs")
    seen = {}
    real_destroy = keys.destroy

    def spy(key_id):
        with pool.connection() as c:
            seen["state"] = jobs.get(c, info["job_ids"][0]).state
        real_destroy(key_id)

    monkeypatch.setattr(keys, "destroy", spy)
    delete_session(info["session_id"], pool=pool, keys=keys)
    assert seen["state"] is JobState.CANCELLED


def test_failing_evictor_does_not_stop_delete(pool, keys, full_session, scan, caplog, assert_gone):
    with pool.connection() as c:
        info = full_session(c, keys, "kaputt-evictor-text")

    def broken(sid, key_id):
        raise RuntimeError("kaputt-evictor-text")

    register_evictor(broken)
    try:
        assert delete_session(info["session_id"], pool=pool, keys=keys)
    finally:
        unregister_evictor(broken)
    assert_gone(pool, keys, info, scan)
    assert "RuntimeError" in caplog.text and "kaputt-evictor-text" not in caplog.text


def test_default_pool_and_keys(db_settings, full_session, scan, assert_gone):
    from footnote.crypto.keys import get_key_manager
    from footnote.db.pool import get_pool

    pool, keys = get_pool(), get_key_manager()
    with pool.connection() as c:
        info = full_session(c, keys, "defaults")
    assert delete_session(info["session_id"])
    assert_gone(pool, keys, info, scan)


def test_register_is_idempotent():
    def fn(sid, key_id):
        return None

    register_evictor(fn)
    register_evictor(fn)
    assert session_delete._EVICTORS.count(fn) == 1
    unregister_evictor(fn)
    assert fn not in session_delete._EVICTORS
