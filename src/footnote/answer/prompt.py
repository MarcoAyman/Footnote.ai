"""Q6 prompt: the exact messages (P4-B).

Templates come from config/prompts/answer.yaml and the reply schema from config/answer.schema.json (both
spine-owned). Earlier turns are re-sent as question + rendered answer with citation labels only; passages of earlier
turns are never re-sent. Notes are rendered exactly as `memory.tracker.render_notes` counts them.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import yaml

from footnote.retrieve.model import HistoryTurn, Lang, Note, Passage
from footnote.settings import Settings, get_settings


@dataclass(frozen=True)
class AnswerPrompts:
    """config/prompts/answer.yaml, parsed; `schema` = config/answer.schema.json."""

    raw: dict[str, Any]
    schema: dict[str, Any]
    sha256: str  # over both files (part of the eval config digest)


def load_prompts(settings: Settings | None = None) -> AnswerPrompts:
    s = settings or get_settings()
    yaml_bytes = (s.resolve(s.paths.prompts_dir) / "answer.yaml").read_bytes()
    schema_bytes = s.resolve(s.paths.answer_schema_path).read_bytes()
    digest = hashlib.sha256()
    for part in (yaml_bytes, schema_bytes):
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return AnswerPrompts(
        raw=yaml.safe_load(yaml_bytes.decode("utf-8")),
        schema=json.loads(schema_bytes.decode("utf-8")),
        sha256=digest.hexdigest(),
    )


# Function words that are frequent in one language and rare in the other (shared spellings such as "in", "an",
# "so", "was", "will" are left out on purpose).
_DE_TEXT = (
    "der die das den dem des und ist sind nicht ein eine einer eines einen einem zu mit von für auf im ich "
    "mein meine meinen wie wann muss müssen kann können darf welche welcher welches wer wo wird werden gilt "
    "bei nach oder über unter hat haben sich auch noch nur vom zum zur dass wenn aus durch gegen ohne bis "
    "beim als einem diese dieser dieses kein keine"
)
_EN_TEXT = (
    "the and is are not of to with from for on my what when must can could may which who where does do did "
    "be been has have at by or under over this that these those there their it its how should would any "
    "no if than into about without"
)
_DE_WORDS = frozenset(_DE_TEXT.split())
_EN_WORDS = frozenset(_EN_TEXT.split())
_WORD_RE = re.compile(r"[^\W\d_]+")


def detect_language(text: str) -> Lang:
    """de|en from a stopword + umlaut/ß count; ties and empty -> de. Deterministic."""
    de = sum(ch in "äöüßÄÖÜ" for ch in text)
    en = 0
    for w in _WORD_RE.findall(text.lower()):
        if w in _DE_WORDS:
            de += 1
        elif w in _EN_WORDS:
            en += 1
    return "en" if en > de else "de"


def _pages(p: Passage) -> str:
    return str(p.page_start) if p.page_end == p.page_start else f"{p.page_start}-{p.page_end}"


def passage_anchor(p: Passage) -> str:
    """Anchor shown to the model and in citations: the block's anchor label, else "S. <printed or PDF page>"."""
    return p.anchor_label or f"S. {p.printed_page or p.page_start}"


def render_context(passages: Sequence[Passage], prompts: AnswerPrompts) -> str:
    """`passage_header` line + text per block, blank line between blocks, in label order."""
    header = prompts.raw["passage_header"]
    blocks = []
    for p in sorted(passages, key=lambda x: int(x.label[1:])):
        head = header.format(
            label=p.label, title=p.title or p.file, anchor=passage_anchor(p), pages=_pages(p)
        )
        blocks.append(f"{head}\n{p.text}")
    return "\n\n".join(blocks)


def render_note(note: Note, prompts: AnswerPrompts) -> str:
    """`note_line` for one note (also served as MemoryNote.text)."""
    return prompts.raw["note_line"].format(
        turn=note.turn_seq,
        user_message=note.user_message,
        reply_gave=note.reply_gave,
        sources=", ".join(note.sources),
    )


def _live_notes(notes: Sequence[Note]) -> list[Note]:
    """Notes in force, oldest first: a failed note (why_null_code) leaves its turn full, so it is never shown."""
    return sorted((n for n in notes if n.why_null_code is None and n.reply_gave), key=lambda n: n.turn_seq)


def system_message(language: Lang, notes: Sequence[Note], prompts: AnswerPrompts) -> str:
    """System prompt naming the answer language, plus the notes block when notes are in force."""
    raw = prompts.raw
    text = raw["system"].format(language_name=raw["languages"][language]).rstrip("\n")
    live = _live_notes(notes)
    if live:
        lines = "\n".join(render_note(n, prompts) for n in live)
        text += "\n\n" + raw["notes_block"].format(notes=lines).rstrip("\n")
    return text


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
    + [user: `user` template with context + question]. Never re-sends earlier passages.

    `history` holds the full (not compacted) turns, oldest first; `HistoryTurn.answer` is already the
    rendered answer with citation labels only (`render.history_answer`)."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_message(language, notes, prompts)}]
    for turn in sorted(history, key=lambda t: t.seq):
        messages.append({"role": "user", "content": turn.question})
        messages.append({"role": "assistant", "content": turn.answer})
    user = prompts.raw["user"].format(context=render_context(passages, prompts), question=question)
    messages.append({"role": "user", "content": user.rstrip("\n")})
    return messages


def response_format(prompts: AnswerPrompts) -> dict[str, Any]:
    """{"type": "json_schema", "json_schema": {"name": "answer", "schema": ..., "strict": true}}."""
    return {
        "type": "json_schema",
        "json_schema": {"name": "answer", "schema": prompts.schema, "strict": True},
    }
