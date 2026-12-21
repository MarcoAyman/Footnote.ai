"""Token estimates with the pinned Qwen tokenizer (plan 8; P4-C). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from footnote.settings import Settings


def count(text: str, *, settings: Settings | None = None) -> int:
    """Raw tokens: `memory.tokenizer_path` via `tokenizers`, encode(text, add_special_tokens=False) (same as
    ingest/tokens.py; reuse it). Tokenizer loaded once, sha256 checked against memory.tokenizer_sha256."""
    raise NotImplementedError("P4-C")


def estimate(text: str, *, settings: Settings | None = None) -> int:
    """ceil(count(text) * memory.estimate_factor)."""
    raise NotImplementedError("P4-C")


def estimate_messages(messages: Sequence[dict[str, Any]], *, settings: Settings | None = None) -> int:
    """Chat-template overhead included: per message the Qwen role markers (<|im_start|>role\\n ... <|im_end|>\\n)
    are counted with the text, then x estimate_factor."""
    raise NotImplementedError("P4-C")
