"""Synthetic passages for the answer tests (no real documents)."""

from __future__ import annotations

import uuid

import pytest

from footnote.retrieve.model import Passage

DOC = uuid.UUID("11111111-2222-4333-8444-555555555555")
DOC8 = DOC.hex[:8]


@pytest.fixture
def passage():
    """passage(label, text, ordinal=..., **overrides) -> a Passage of the synthetic document DOC."""

    def make(label: str, text: str, *, ordinal: int = 1, char_start: int = 0, **kw) -> Passage:
        cid = f"{DOC8}:{ordinal:05d}"
        base = {
            "label": label,
            "chunk_id": cid,
            "leaf_ids": [cid],
            "document_id": DOC,
            "level": "leaf",
            "text": text,
            "char_start": char_start,
            "char_end": char_start + len(text),
            "page_start": 1,
            "page_end": 1 + text.count("\f"),
            "printed_page": "1",
            "anchor_label": f"§ {ordinal} Abs. 1",
            "trail": "Mietvertrag > Mietzeit",
            "title": "Mietvertrag (synthetisch)",
            "file": "lease.pdf",
            "tokens": max(1, len(text) // 4),
            "fused_rank": ordinal,
        }
        base.update(kw)
        return Passage(**base)

    return make
