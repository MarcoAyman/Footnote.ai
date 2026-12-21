"""Q3 BM25 arm, in RAM (plan 9.2; P4-A). Stub: signatures fixed by the P4 spine.

PyStemmer Snowball (`retrieval.stemmer_languages`) with a memoised word -> stem map; a document's leaves are stemmed
with its own language (documents.language), the query with both. Per-document numpy CSR postings; per query the
scope's postings are merged and IDF/avgdl computed over the scope (k1, b from settings). The library is built in a
threadpool at API start (never blocking the event loop; build ms in /health); session uploads are added when the
session is first used and dropped on session delete / idle. Decrypted text is discarded after tokenising.
"""

from __future__ import annotations

import uuid
from typing import Any

from footnote.retrieve.model import ArmResult, ChunkFacts, Scope
from footnote.settings import Settings


def tokenize(text: str, language: str) -> list[str]:
    """Lowercase word tokens (letters/digits, §-numbers like 573c kept), stemmed for `language` (de|en)."""
    raise NotImplementedError("P4-A")


class Bm25Store:
    """Process singleton holding postings + ChunkFacts for every loaded document."""

    build_ms: int | None

    def build_library(self, conn: Any, *, keys: Any, settings: Settings) -> None:
        raise NotImplementedError("P4-A")

    def ensure_session(self, conn: Any, session_id: uuid.UUID, *, keys: Any, settings: Settings) -> None:
        """Load the session's ready uploads not loaded yet (idempotent)."""
        raise NotImplementedError("P4-A")

    def drop_session(self, session_id: uuid.UUID) -> None:
        raise NotImplementedError("P4-A")

    def drop_document(self, document_id: uuid.UUID) -> None:
        raise NotImplementedError("P4-A")

    def facts(self, chunk_id: str) -> ChunkFacts | None:
        raise NotImplementedError("P4-A")

    def search(self, query: str, scope: Scope, *, top_k: int) -> tuple[ArmResult, list[str]]:
        """-> (arm result ranked by (score desc, chunk_id asc), the query stems used)."""
        raise NotImplementedError("P4-A")


def get_store() -> Bm25Store:
    raise NotImplementedError("P4-A")
