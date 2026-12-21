"""Q6 prompt: the exact messages (P4-B). Stub: signatures fixed by the P4 spine."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from footnote.retrieve.model import HistoryTurn, Lang, Note, Passage
from footnote.settings import Settings


@dataclass(frozen=True)
class AnswerPrompts:
    """config/prompts/answer.yaml, parsed; `schema` = config/answer.schema.json."""

    raw: dict[str, Any]
    schema: dict[str, Any]
    sha256: str  # over both files (part of the eval config digest)


def load_prompts(settings: Settings | None = None) -> AnswerPrompts:
    raise NotImplementedError("P4-B")


def detect_language(text: str) -> Lang:
    """de|en from a stopword + umlaut/ß count; ties and empty -> de. Deterministic."""
    raise NotImplementedError("P4-B")


def render_context(passages: Sequence[Passage], prompts: AnswerPrompts) -> str:
    """`passage_header` line + text per block, blank line between blocks, in label order."""
    raise NotImplementedError("P4-B")


def render_note(note: Note, prompts: AnswerPrompts) -> str:
    """`note_line` for one note (also served as MemoryNote.text)."""
    raise NotImplementedError("P4-B")


def build_messages(
    *,
    question: str,
    language: Lang,
    passages: Sequence[Passage],
    history: Sequence[HistoryTurn],
    notes: Sequence[Note],
    prompts: AnswerPrompts,
) -> list[dict[str, Any]]:
    """[system (+ notes_block when notes)] + per history turn [user question, assistant rendered answer]
    + [user: `user` template with context + question]. Never re-sends earlier passages."""
    raise NotImplementedError("P4-B")


def response_format(prompts: AnswerPrompts) -> dict[str, Any]:
    """{"type": "json_schema", "json_schema": {"name": "answer", "schema": ..., "strict": true}}."""
    raise NotImplementedError("P4-B")
