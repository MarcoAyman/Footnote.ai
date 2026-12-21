"""Compaction notes + overflow rescue (plan 8; P4-C). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from typing import Any

from footnote.retrieve.model import CompactionResult, HistoryTurn, Note
from footnote.settings import Settings


def write_note(turn: HistoryTurn, sources: Sequence[str], *, settings: Settings | None = None) -> Note:
    """One local call (memory.note_provider, never cloud) with prompts/memory.yaml note_system/note_user;
    response_format = note.schema.json $defs/model_reply; reply_gave cut to note_reply_max_words words. Failure ->
    Note with why_null_code (note_failed | notes_off when Ollama is down), reply_gave ""."""
    raise NotImplementedError("P4-C")


def compact(
    conn: Any,
    session_id: uuid.UUID,
    seqs: Sequence[int],
    *,
    mode: str,
    keys: Any,
    settings: Settings | None = None,
) -> CompactionResult:
    """sessions.status = compacting (new turns get 409) for the duration, restored in `finally`; one note per seq,
    oldest first, stored via db.repos.notes.insert (note_enc or why_null_code). A failed note leaves that turn full."""
    raise NotImplementedError("P4-C")


def rescue(
    conn: Any,
    session_id: uuid.UUID,
    history: Sequence[HistoryTurn],
    notes: Sequence[Note],
    *,
    keep_last: int,
    still_overflows: Callable[[list[Note]], bool],
    keys: Any,
    settings: Settings | None = None,
) -> tuple[CompactionResult, list[Note]]:
    """Overflow rescue before a call: compact all full turns but the last `keep_last`; if `still_overflows`, compact
    those too; returns the result and the notes now in force. The caller raises window_overflow if it still fails.
    The new message itself is never cut."""
    raise NotImplementedError("P4-C")
