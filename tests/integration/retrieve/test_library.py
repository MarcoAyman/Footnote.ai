"""Acceptance 2 on the real library (the main database, read-only): the StGB question is refused at Q2, a UStG
question reaches Q3 with >= 1 hit. Skipped until the library ingest has run (fewer than MIN_DOCS searchable library
documents, or none holding or citing UStG): run `make ingest-library` first, then
`uv run pytest -q -m integration tests/integration/retrieve/test_library.py`.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from footnote.retrieve import anchors as anc
from footnote.retrieve.dense import dense_search
from footnote.retrieve.lexical import Bm25Store
from footnote.retrieve.scope import law_check, resolve_scope
from footnote.types import StageStatus

ROOT = Path(__file__).resolve().parents[3]
MIN_DOCS = 20
STGB_Q = "Ist Diebstahl nach § 242 StGB strafbar?"
USTG_Q = "Wann muss nach § 14 UStG eine Rechnung ausgestellt werden?"


@pytest.fixture(scope="module")
def library():
    """(settings, keys, connection) on the real database, or a skip when the library is not ingested."""
    import psycopg

    from footnote.crypto.keys import KeyManager
    from footnote.settings import DEFAULT_ENV_PATH, load_settings

    env = {k: v for k, v in os.environ.items() if k not in ("FOOTNOTE_SETTINGS", "FOOTNOTE_ENV_FILE")}
    settings = load_settings(ROOT / "config" / "settings.yaml", env_file=DEFAULT_ENV_PATH, environ=env)
    conn = psycopg.connect(settings.db_conninfo(), connect_timeout=3)
    try:
        n = conn.execute(
            "SELECT count(*) FROM documents WHERE scope = 'library' AND status = 'ready' AND searchable"
        ).fetchone()[0]
        if n < MIN_DOCS:
            pytest.skip(f"library not ingested ({n} searchable documents); run make ingest-library")
        yield settings, KeyManager.from_settings(settings), conn
    finally:
        conn.close()


def test_stgb_refused_at_q2_and_ustg_reaches_q3(library):
    settings, keys, conn = library
    lex = anc.load_lexicon(settings)
    scope = resolve_scope(conn, session_id=None, document_ids=None, keys=keys)
    if "USTG" not in scope.held_laws + scope.cited_laws:
        pytest.skip("no library document holds or cites UStG yet")
    _, refusal = law_check(anc.parse_anchors(STGB_Q, lex), scope)
    assert refusal is not None and refusal.stage == 2 and refusal.codes == ["law_not_in_scope:STGB"]
    qa = anc.parse_anchors(USTG_Q, lex)
    _, refusal = law_check(qa, scope)
    assert refusal is None
    top_k = settings.retrieval.top_k_per_arm
    store = Bm25Store()
    store.ensure_scope(conn, scope, keys=keys, settings=settings)
    bm25, _ = store.search(USTG_Q, scope, top_k=top_k)
    anchor = anc.anchor_arm(conn, qa, scope, keys=keys, top_k=top_k)
    dense, _ = dense_search(conn, USTG_Q, scope, top_k=top_k, settings=settings)
    assert bm25.status == StageStatus.OK
    assert len(bm25.hits) + len(anchor.hits) + len(dense.hits) >= 1
