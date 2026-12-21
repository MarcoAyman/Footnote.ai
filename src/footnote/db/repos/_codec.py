"""Shared helpers for the repos (P1a helper module): column sealing, JSON payloads, vectors as text.

Every encrypted column goes through `seal` / `unseal`, which bind the value to (table, column, pk) as the
AAD (brief S3). Vectors cross the wire as pgvector text so the repos work on any connection, with or without
the pgvector type registration.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

import numpy as np

from footnote.crypto.cipher import aad, decrypt_text, encrypt_text


def seal(dek: bytes, table: str, column: str, pk: tuple[object, ...], value: str | None) -> bytes | None:
    return None if value is None else encrypt_text(dek, value, aad(table, column, pk))


def unseal(dek: bytes, table: str, column: str, pk: tuple[object, ...], blob: bytes | None) -> str | None:
    return None if blob is None else decrypt_text(dek, blob, aad(table, column, pk))


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def seal_json(dek: bytes, table: str, column: str, pk: tuple[object, ...], obj: Any) -> bytes | None:
    return None if obj is None else seal(dek, table, column, pk, dumps(obj))


def unseal_json(dek: bytes, table: str, column: str, pk: tuple[object, ...], blob: bytes | None) -> Any:
    text = unseal(dek, table, column, pk, blob)
    return None if text is None else json.loads(text)


def vector_text(vec: Sequence[float] | np.ndarray | None) -> str | None:
    if vec is None:
        return None
    arr = np.asarray(vec, dtype=np.float32).ravel()
    if not np.all(np.isfinite(arr)):
        raise ValueError("embedding has a non-finite value")
    return "[" + ",".join(repr(float(x)) for x in arr) + "]"


def parse_vector(text: str | None) -> np.ndarray | None:
    if text is None:
        return None
    return np.array(text.strip("[]").split(","), dtype=np.float32)
