"""traces.session_id comes from the subject (turn or upload), so the 9.3 cascade deletes it even when the caller
passed no session_id."""

from __future__ import annotations

import os

from footnote.db.repos import documents, sessions, traces, turns
from footnote.db.session_delete import delete_session
from footnote.types import Provider


def _trace(conn, dek, subject, subject_id, **kw):
    return traces.insert(
        conn, dek=dek, subject=subject, subject_id=subject_id, stage=0, name="s", status="ok", **kw
    )


def test_session_scoped_traces_get_their_session_and_die_with_it(pool, keys):
    with pool.connection() as conn:
        s = sessions.create(conn, keys=keys, title="t")
        other = sessions.create(conn, keys=keys, title="o")
        dek = keys.dek(s.key_id)
        up = documents.insert_upload(
            conn, keys=keys, session_id=s.id, file_bytes=os.urandom(16), name="u.pdf"
        )
        t = turns.create(conn, keys=keys, session_id=s.id, question="q", provider=Provider.OLLAMA)
        lib = documents.insert_library(conn, keys=keys, file_bytes=os.urandom(16), name="lib.pdf")
        lib_dek = keys.dek(lib.key_id)
        on_upload = _trace(conn, dek, "ingest", up.id)
        on_turn = _trace(conn, dek, "turn", t.id)
        wrong_session = _trace(conn, dek, "turn", t.id, session_id=other.id)  # the subject wins
        on_library = _trace(conn, lib_dek, "ingest", lib.id)
    assert on_upload.session_id == s.id and on_turn.session_id == s.id and wrong_session.session_id == s.id
    assert on_library.session_id is None

    assert delete_session(s.id, pool=pool, keys=keys)
    with pool.connection() as conn:
        left = {
            r[0]
            for r in conn.execute(
                "SELECT id FROM traces WHERE id = ANY(%s)",
                ([on_upload.id, on_turn.id, wrong_session.id, on_library.id],),
            )
        }
    assert left == {on_library.id}
    delete_session(other.id, pool=pool, keys=keys)
