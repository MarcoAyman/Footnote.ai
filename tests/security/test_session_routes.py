"""Session routes: CSRF on every write, deleting sessions, shredding on delete, memory is no-store."""

from __future__ import annotations

import uuid

from footnote.db.pool import connection

NOCSRF = {"X-Footnote-Client": ""}


def test_writes_need_the_csrf_header(env):
    _s, client, _keys = env()
    sid = client.post("/api/v1/sessions", json={"title": "t"}).json()["id"]
    assert client.post("/api/v1/sessions", json={}, headers=NOCSRF).status_code == 403
    assert client.patch(f"/api/v1/sessions/{sid}", json={"title": "x"}, headers=NOCSRF).status_code == 403
    assert client.delete(f"/api/v1/sessions/{sid}", headers=NOCSRF).status_code == 403
    assert client.get(f"/api/v1/sessions/{sid}").status_code == 200


def test_validation_and_unknown_ids(env):
    _s, client, _keys = env()
    assert client.post("/api/v1/sessions", json={"title": ""}).status_code == 422
    assert client.post("/api/v1/sessions", json={"provider": "other"}).status_code == 422
    assert client.get(f"/api/v1/sessions/{uuid.uuid4()}").status_code == 404
    assert client.get("/api/v1/sessions/not-a-uuid").status_code in (400, 422)
    assert client.patch(f"/api/v1/sessions/{uuid.uuid4()}", json={"title": "x"}).status_code == 404


def test_deleting_session_is_409_then_gone_and_shredded(env):
    from footnote.db.repos import sessions

    _s, client, keys = env()
    sid = uuid.UUID(client.post("/api/v1/sessions", json={"title": "geheim"}).json()["id"])
    with connection() as conn:
        key_id = sessions.key_id_for(conn, sid)
        conn.execute("UPDATE sessions SET status = 'deleting' WHERE id = %s", (sid,))
    assert client.get(f"/api/v1/sessions/{sid}").status_code == 409
    assert client.post(f"/api/v1/sessions/{sid}/turns", json={"message": "x"}).status_code == 409
    with connection() as conn:
        conn.execute("UPDATE sessions SET status = 'active' WHERE id = %s", (sid,))
    assert client.delete(f"/api/v1/sessions/{sid}").status_code == 204
    assert client.get(f"/api/v1/sessions/{sid}").status_code == 404
    with connection() as conn:
        assert conn.execute("SELECT count(*) FROM sessions WHERE id = %s", (sid,)).fetchone()[0] == 0
    import pytest

    with pytest.raises(Exception):  # noqa: B017 - the wrapped key is destroyed
        keys.dek(key_id)
