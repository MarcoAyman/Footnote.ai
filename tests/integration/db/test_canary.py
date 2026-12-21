"""Canary (plan P1a, 9.5): plaintext written through every encrypted column never appears in Postgres."""

import uuid

from footnote.db.repos import chunks, documents, notes, sessions, traces, turns

EXPECTED_ENC = {
    ("sessions", "title_enc"),
    ("documents", "name_enc"),
    ("documents", "title_enc"),
    ("documents", "case_no_enc"),
    ("pages", "text_enc"),
    ("pages", "boxes_enc"),  # 002: offsets + coordinates only (no text), so the canary cannot appear in it
    ("chunks", "text_enc"),
    ("chunks", "trail_enc"),
    ("turns", "question_enc"),
    ("turns", "rewrite_enc"),
    ("turns", "answer_enc"),
    ("turns", "citations_enc"),
    ("turns", "reasoning_enc"),
    ("notes", "note_enc"),
    ("traces", "payload_enc"),
}


def test_canary_never_in_clear(pool, keys, full_session, scan):
    canary = f"KANARIE-{uuid.uuid4().hex}-Mieterhoehung"
    with pool.connection() as c:
        info = full_session(c, keys, canary)

    with pool.connection() as c:
        # The schema has exactly the encrypted columns the builder filled (a new *_enc column fails here
        # until the canary covers it).
        enc = {
            (t, col)
            for t, col in c.execute(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema = 'public' AND column_name LIKE %s",
                ("%\\_enc",),
            )
        }
        assert enc == EXPECTED_ENC

        # Not vacuous: each encrypted column holds a value from this session and it decrypts to the canary.
        sid, did, tid = info["session_id"], info["upload_id"], info["turn_id"]
        assert canary in sessions.get(c, sid, keys=keys).title
        up = documents.get(c, did, keys=keys)
        lib = documents.get(c, info["library_id"], keys=keys)
        assert all(canary in v for v in (up.name, up.title, up.case_no, lib.name, lib.title, lib.case_no))
        assert canary in documents.get_page(c, did, 1, keys=keys).text
        ch = chunks.list_for_document(c, did, keys=keys)[0]
        assert canary in ch.text and canary in ch.trail
        t = turns.get(c, tid, keys=keys)
        assert all(
            canary in v for v in (t.question, t.rewrite, t.answer, t.reasoning, t.citations[0]["quote"])
        )
        assert canary in notes.get(c, tid, keys=keys).note
        dek = keys.dek(info["key_id"])
        assert all(canary in traces.get(c, x, dek=dek).payload["x"] for x in info["trace_ids"])

        # Every row of every table, as JSON text (bytea renders as hex): no canary, plain or hex.
        hex_canary = canary.encode().hex()
        for table, rows in scan(c).items():
            for row in rows:
                assert canary not in row and hex_canary not in row, f"canary in clear in {table}"
        # And the raw bytes of every encrypted value.
        for table, col in sorted(enc):
            for (blob,) in c.execute(f"SELECT {col} FROM {table} WHERE {col} IS NOT NULL"):
                assert canary.encode() not in bytes(blob)

    # Files outside Postgres: the encrypted blob and the keystore hold no plaintext either.
    assert canary.encode() not in info["blob"].read_bytes()
    assert canary.encode() not in keys.keystore.path.read_bytes()
