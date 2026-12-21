"""Token counts with the pinned chat tokenizer (P6): chunk tokens, parent cap, hard leaf max. Owner: P2-B.

The tokenizer file is `memory.tokenizer_path` (fetched and sha256-checked by `make tokenizer`). It is loaded once
per path and counts `encode(text, add_special_tokens=False)`, the same count the query side uses for estimates.
"""

from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache

from tokenizers import Tokenizer

from footnote.settings import Settings, get_settings


@lru_cache(maxsize=4)
def _load(path: str) -> Tokenizer:
    return Tokenizer.from_file(path)


def _tokenizer(settings: Settings | None) -> Tokenizer:
    s = settings or get_settings()
    return _load(str(s.resolve(s.memory.tokenizer_path)))


def count_tokens(text: str, settings: Settings | None = None) -> int:
    """Tokens of `text` under the pinned tokenizer (no special tokens)."""
    if not text:
        return 0
    return len(_tokenizer(settings).encode(text, add_special_tokens=False).ids)


def count_tokens_many(texts: Sequence[str], settings: Settings | None = None) -> list[int]:
    """Batch form of count_tokens (same counts, one call into the Rust tokenizer)."""
    if not texts:
        return []
    encs = _tokenizer(settings).encode_batch(list(texts), add_special_tokens=False)
    return [len(e.ids) for e in encs]
