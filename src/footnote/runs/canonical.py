"""Canonical JSON: the only serialiser for hashes, run files and recorded bodies (decision S6, rules 3.4).

`json.dumps(sort_keys, compact separators, ensure_ascii=False, allow_nan=False)` after normalising values:
floats rounded to `float_dp` (-0.0 becomes 0.0), NaN/inf rejected, tuples to lists, sets rejected, dict keys must
be str, datetime to UTC ISO with Z, UUID to str, Enum to value, Path to posix str, pydantic models dumped first.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path, PurePath
from typing import Any

from pydantic import BaseModel

DEFAULT_FLOAT_DP = 6


def _norm(obj: Any, dp: int) -> Any:
    if isinstance(obj, BaseModel):
        return _norm(obj.model_dump(mode="json"), dp)
    if isinstance(obj, Enum):
        return _norm(obj.value, dp)
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError("NaN and infinity are not allowed in canonical JSON")
        r = round(obj, dp)
        return 0.0 if r == 0 else r
    if isinstance(obj, datetime):
        if obj.tzinfo is None:
            raise ValueError("naive datetime in canonical JSON")
        return obj.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, PurePath):
        return obj.as_posix()
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if not isinstance(k, str):
                raise TypeError("canonical JSON dict keys must be str")
            out[k] = _norm(v, dp)
        return out
    if isinstance(obj, (list, tuple)):
        return [_norm(v, dp) for v in obj]
    raise TypeError(f"not canonical-serialisable: {type(obj).__name__}")


def canonical_json(obj: Any, float_dp: int = DEFAULT_FLOAT_DP) -> str:
    return json.dumps(
        _norm(obj, float_dp), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def canonical_bytes(obj: Any, float_dp: int = DEFAULT_FLOAT_DP) -> bytes:
    return canonical_json(obj, float_dp).encode("utf-8")


def sha256_canonical(obj: Any) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write_json(path: Path, obj: Any) -> None:
    """Canonical JSON plus one trailing newline, UTF-8, atomic (tmp file + rename)."""
    _atomic_write(Path(path), canonical_bytes(obj) + b"\n")


def write_jsonl(path: Path, rows: Iterable[Any]) -> None:
    """One canonical JSON object per line, atomic."""
    data = b"".join(canonical_bytes(r) + b"\n" for r in rows)
    _atomic_write(Path(path), data)
