"""Token estimates with the pinned Qwen tokenizer (plan 8; P4-C).

Counts reuse `ingest.tokens` (same tokenizer file, same `encode(add_special_tokens=False)`); the file's sha256 is
checked once per path against `memory.tokenizer_sha256`. Estimates are counts x `memory.estimate_factor`.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from footnote.ingest.tokens import count_tokens
from footnote.settings import Settings, get_settings


@lru_cache(maxsize=4)
def _checked(path: str, expected: str) -> bool:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != expected:
        raise RuntimeError("tokenizer sha256 does not match memory.tokenizer_sha256")
    return True


def count(text: str, *, settings: Settings | None = None) -> int:
    """Raw tokens of `text` under the pinned tokenizer (no special tokens added)."""
    s = settings or get_settings()
    _checked(str(s.resolve(s.memory.tokenizer_path)), s.memory.tokenizer_sha256)
    return count_tokens(text, s)


def estimate(text: str, *, settings: Settings | None = None) -> int:
    """ceil(count(text) * memory.estimate_factor)."""
    s = settings or get_settings()
    return math.ceil(round(count(text, settings=s) * s.memory.estimate_factor, 6))


def estimate_messages(messages: Sequence[dict[str, Any]], *, settings: Settings | None = None) -> int:
    """Chat-template overhead included: each message is counted as `<|im_start|>role\\n content <|im_end|>\\n`, plus
    the closing `<|im_start|>assistant\\n` generation prompt, then x estimate_factor."""
    s = settings or get_settings()
    parts = [f"<|im_start|>{m.get('role', 'user')}\n{m.get('content') or ''}<|im_end|>\n" for m in messages]
    parts.append("<|im_start|>assistant\n")
    return estimate("".join(parts), settings=s)
