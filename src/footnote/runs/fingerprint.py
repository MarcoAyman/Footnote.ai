"""Index and config fingerprints (plan 9.4, 10.8)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from footnote.runs.canonical import canonical_bytes, sha256_canonical
from footnote.settings import REPO_ROOT, Settings, get_settings


@dataclass(frozen=True)
class ChunkPrint:
    document_id: str
    ordinal: int
    display_id: str
    text_sha256: str
    anchors: dict[str, str | None]
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    tokens: int


def _payload(chunks: Iterable[ChunkPrint], embedder_digest: str) -> dict[str, Any]:
    rows = sorted(chunks, key=lambda c: (c.document_id, c.ordinal))
    return {
        "chunks": [
            [
                c.display_id,
                c.text_sha256,
                c.anchors,
                c.page_start,
                c.page_end,
                c.char_start,
                c.char_end,
                c.tokens,
            ]
            for c in rows
        ],
        "embedder_digest": embedder_digest,
    }


def index_fingerprint(chunks: Iterable[ChunkPrint], embedder_digest: str) -> str:
    """sha256 of the sorted chunk prints; independent of input order."""
    return sha256_canonical(_payload(chunks, embedder_digest))


def upload_fingerprint(dek: bytes, chunks: Iterable[ChunkPrint], embedder_digest: str) -> str:
    """Keyed variant for private uploads: HMAC under the session DEK (a hash would leak guessable text)."""
    from footnote.crypto.cipher import hmac_hex  # lazy: P1a owns crypto

    return hmac_hex(dek, canonical_bytes(_payload(chunks, embedder_digest)))


def config_digest(settings: Settings | None = None) -> str:
    """Digest of the public settings values plus the bytes of every other config file (comments in
    settings.yaml cannot move it, because only parsed values are hashed)."""
    s = settings or get_settings()
    cfg = REPO_ROOT / "config"
    files: dict[str, str] = {}
    paths = [*cfg.rglob("*.yaml"), *cfg.rglob("*.json"), *cfg.glob("ollama/*.Modelfile")]
    for p in sorted(set(paths)):
        rel = p.relative_to(REPO_ROOT).as_posix()
        if rel == "config/settings.yaml" or not p.is_file():
            continue
        files[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return sha256_canonical({"settings": s.public_dump(), "files": files})


def max_vector_deviation(a: np.ndarray, b: np.ndarray) -> float:
    """max over rows of |1 - cos(a_i, b_i)|."""
    a = np.atleast_2d(np.asarray(a, dtype=np.float64))
    b = np.atleast_2d(np.asarray(b, dtype=np.float64))
    cos = (a * b).sum(axis=1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
    return float(np.max(np.abs(1.0 - cos)))
