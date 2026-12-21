"""Q3 dense arm: exact pgvector search, no HNSW (D2; P4-A).

The query is embedded alone (embedding.query_one_at_a_time) with the Qwen3 instruction from prompts/answer.yaml, so
its vector does not depend on what else is in a batch. The search is a full scan ordered by cosine distance: there is
no ANN index, so the top 50 is the exact top 50.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
import yaml

from footnote.db.repos import chunks as chunks_repo
from footnote.db.repos._codec import vector_text
from footnote.ingest.embed import embed_texts
from footnote.retrieve.model import ArmHit, ArmName, ArmResult, QueryCode, Scope
from footnote.settings import Settings, get_settings
from footnote.types import StageStatus, chunk_display_id

TIE_PAD = 16  # rows fetched past top_k so ties at the cut are decided by chunk_id in Python
_INSTR: dict[tuple[str, float], str] = {}
_LOCK = threading.Lock()


def query_instruction(settings: Settings | None = None) -> str:
    """`embed_query_instruction` from prompts/answer.yaml (cached per mtime); holds `{query}`."""
    s = settings or get_settings()
    path = Path(s.resolve(s.paths.prompts_dir)) / "answer.yaml"
    key = (str(path), path.stat().st_mtime)
    with _LOCK:
        hit = _INSTR.get(key)
    if hit is None:
        hit = str(yaml.safe_load(path.read_text(encoding="utf-8"))["embed_query_instruction"])
        with _LOCK:
            _INSTR.clear()
            _INSTR[key] = hit
    return hit


def embed_query(query: str, *, settings: Settings | None = None) -> np.ndarray:
    """One query alone (embedding.query_one_at_a_time) through ingest.embed.embed_texts, wrapped in
    prompts/answer.yaml `embed_query_instruction`. Shape (dims,), L2-normalised."""
    s = settings or get_settings()
    text = query_instruction(s).replace("{query}", query)
    return embed_texts([text], settings=s)[0]


def dense_arm(conn: Any, vector: np.ndarray, scope: Scope, *, top_k: int) -> ArmResult:
    """`ORDER BY embedding <=> %s` over leaves of scope documents with an embedding; score = 1 - distance (cosine).
    Exact by construction (no ANN index exists). Ties: (score desc, chunk_id asc), applied in Python after fetching
    a few rows past top_k so ties at the cut are decided deterministically. A database error -> status failed."""
    t0 = time.perf_counter()
    if not scope.document_ids:
        return ArmResult(arm=ArmName.DENSE, status=StageStatus.OK, ms=0)
    try:
        with conn.transaction():
            rows, searched = chunks_repo.dense_top(
                conn, vector_text(vector) or "", scope.document_ids, top_k + TIE_PAD
            )
    except Exception:  # noqa: BLE001 - an arm failure is listed, never raised (Q5)
        return ArmResult(
            arm=ArmName.DENSE,
            status=StageStatus.FAILED,
            ms=int((time.perf_counter() - t0) * 1000),
            code=QueryCode.ARM_FAILED.value,
        )
    ranked = sorted(
        ((cos, chunk_display_id(did, o), did, o) for did, o, cos in rows), key=lambda r: (-r[0], r[1])
    )
    hits = [
        ArmHit(chunk_id=cid, document_id=did, ordinal=o, rank=i, score=cos)
        for i, (cos, cid, did, o) in enumerate(ranked[:top_k], start=1)
    ]
    return ArmResult(
        arm=ArmName.DENSE,
        status=StageStatus.OK,
        ms=int((time.perf_counter() - t0) * 1000),
        searched=searched,
        hits=hits,
    )


def dense_search(
    conn: Any, query: str, scope: Scope, *, top_k: int, settings: Settings | None = None
) -> tuple[ArmResult, int]:
    """embed_query + dense_arm; an embedding failure (Ollama down, digest mismatch) -> a failed arm.
    Returns (arm result, embed ms)."""
    t0 = time.perf_counter()
    try:
        vec = embed_query(query, settings=settings)
    except Exception:  # noqa: BLE001 - listed as arm_failed:dense by the caller
        ms = int((time.perf_counter() - t0) * 1000)
        return ArmResult(
            arm=ArmName.DENSE, status=StageStatus.FAILED, ms=ms, code=QueryCode.ARM_FAILED.value
        ), ms
    embed_ms = int((time.perf_counter() - t0) * 1000)
    return dense_arm(conn, vec, scope, top_k=top_k), embed_ms
