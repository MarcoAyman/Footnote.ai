"""Q3 dense arm: exact pgvector search, no HNSW (D2; P4-A). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from typing import Any

import numpy as np

from footnote.retrieve.model import ArmResult, Scope
from footnote.settings import Settings


def embed_query(query: str, *, settings: Settings | None = None) -> np.ndarray:
    """One query alone (embedding.query_one_at_a_time) through ingest.embed.embed_texts, wrapped in
    prompts/answer.yaml `embed_query_instruction`. Shape (dims,), L2-normalised."""
    raise NotImplementedError("P4-A")


def dense_arm(conn: Any, vector: np.ndarray, scope: Scope, *, top_k: int) -> ArmResult:
    """`ORDER BY embedding <=> %s` over leaves of scope documents with an embedding; score = 1 - distance (cosine).
    Exact by construction (no ANN index exists). Ties: (score desc, chunk_id asc), applied in Python after fetching
    a few rows past top_k so ties at the cut are decided deterministically."""
    raise NotImplementedError("P4-A")
