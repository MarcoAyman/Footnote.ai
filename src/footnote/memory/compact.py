"""Compaction notes + overflow rescue (plan 8; P4-C).

Notes always run on the local model (`memory.note_provider`), never cloud, one call per turn, oldest first. A note
is stored as the JSON of `config/note.schema.json` (turn, user_message, reply_gave, sources) in `notes.note_enc`.
"""

from __future__ import annotations

import contextlib
import json
import time
import uuid
from collections.abc import Callable, Sequence
from typing import Any

import yaml

from footnote.db.repos import notes as notes_repo
from footnote.db.repos import sessions as sessions_repo
from footnote.db.repos import turns as turns_repo
from footnote.llm.client import LLMClient, ProviderError
from footnote.llm.profiles import get_profile
from footnote.memory import tracker
from footnote.retrieve.model import CompactionResult, HistoryTurn, Note, QueryCode
from footnote.settings import Settings, get_settings
from footnote.types import Provider, ProviderReason, SessionStatus, TurnStatus

_REPLY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["reply_gave"],
    "properties": {"reply_gave": {"type": "string", "minLength": 1, "maxLength": 600}},
}
_NOTE_TOKENS = 400


def _prompts(s: Settings) -> dict[str, Any]:
    with open(s.resolve(s.paths.prompts_dir) / "memory.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _client(s: Settings) -> LLMClient:
    """The local client for notes (a seam for tests)."""
    return LLMClient(get_profile(Provider.OLLAMA, s), settings=s)


def _cut_words(text: str, n: int) -> str:
    words = text.split()
    return " ".join(words[:n]) if len(words) > n else " ".join(words)


def write_note(turn: HistoryTurn, sources: Sequence[str], *, settings: Settings | None = None) -> Note:
    """One local call (memory.note_provider, never cloud) with prompts/memory.yaml note_system/note_user;
    response_format = note.schema.json $defs/model_reply; reply_gave cut to note_reply_max_words words. Failure ->
    Note with why_null_code (note_failed | notes_off when Ollama is down), reply_gave ""."""
    s = settings or get_settings()
    p = _prompts(s)
    model = s.providers.ollama.chat_model
    base = {"turn_seq": turn.seq, "user_message": turn.question, "sources": list(sources), "model": model}
    messages = [
        {"role": "system", "content": p["note_system"].format(max_words=s.memory.note_reply_max_words)},
        {"role": "user", "content": p["note_user"].format(user_message=turn.question, answer=turn.answer)},
    ]
    rf = {
        "type": "json_schema",
        "json_schema": {"name": "model_reply", "schema": _REPLY_SCHEMA, "strict": True},
    }
    try:
        res = _client(s).chat(
            messages, model=model, thinking=False, response_format=rf, max_tokens=_NOTE_TOKENS
        )
        reply = json.loads(res.content)["reply_gave"]
        if not isinstance(reply, str):
            raise TypeError
        reply = _cut_words(reply, s.memory.note_reply_max_words)[:600]
        if not reply:
            raise ValueError
    except ProviderError as exc:
        off = exc.reason in (ProviderReason.UNAVAILABLE, ProviderReason.RETIRED)
        code = QueryCode.NOTES_OFF if off else QueryCode.NOTE_FAILED
        return Note(**base, reply_gave="", why_null_code=code.value)
    except (ValueError, KeyError, TypeError):
        return Note(**base, reply_gave="", why_null_code=QueryCode.NOTE_FAILED.value)
    return Note(**base, reply_gave=reply)


def _note_json(n: Note) -> str:
    return json.dumps(
        {
            "turn": n.turn_seq,
            "user_message": n.user_message,
            "reply_gave": n.reply_gave,
            "sources": n.sources,
        },
        ensure_ascii=False,
    )


def _history_turn(row: turns_repo.TurnRow) -> tuple[HistoryTurn, list[str]]:
    """A stored turn as re-sent (question + rendered answer, labels only) and its citation labels."""
    cites = row.citations or []
    answer = row.answer or ""
    with contextlib.suppress(Exception):  # render not built / odd citation: the plain answer stands
        from footnote.answer.render import history_answer
        from footnote.retrieve.model import Citation

        answer = history_answer(answer, [Citation.model_validate(c) for c in cites])
    sources = [str(c.get("anchor")) for c in cites if isinstance(c, dict) and c.get("anchor")]
    return HistoryTurn(seq=row.seq, question=row.question, answer=answer, status=row.status), sources


def load_notes(conn: Any, session_id: uuid.UUID, *, keys: Any) -> list[Note]:
    """Notes in force for a session (failed notes are not returned: their turns stay full), oldest first."""
    out: list[Note] = []
    for r in notes_repo.list_for_session(conn, session_id, keys=keys):
        if r.note is None or r.why_null_code is not None:
            continue
        d = json.loads(r.note)
        out.append(
            Note(
                turn_seq=d["turn"],
                user_message=d["user_message"],
                reply_gave=d["reply_gave"],
                sources=d.get("sources", []),
                model=r.model,
            )
        )
    return sorted(out, key=lambda n: n.turn_seq)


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
    s = settings or get_settings()
    t0 = time.monotonic()
    noted: list[int] = []
    failed: list[int] = []
    rows = {r.seq: r for r in turns_repo.list_for_session(conn, session_id, keys=keys)}
    sessions_repo.set_status(conn, session_id, SessionStatus.COMPACTING)
    conn.commit()
    try:
        for seq in sorted(seqs):
            row = rows.get(seq)
            if row is None or row.status is TurnStatus.FAILED:
                failed.append(seq)
                continue
            turn, sources = _history_turn(row)
            note = write_note(turn, sources, settings=s)
            if note.why_null_code is None:
                notes_repo.insert(
                    conn,
                    keys=keys,
                    turn_id=row.id,
                    session_id=session_id,
                    note=_note_json(note),
                    model=note.model,
                )
                noted.append(seq)
            else:
                notes_repo.insert(
                    conn,
                    keys=keys,
                    turn_id=row.id,
                    session_id=session_id,
                    why_null_code=note.why_null_code,
                    model=note.model,
                )
                failed.append(seq)
            conn.commit()
    finally:
        sessions_repo.set_status(conn, session_id, SessionStatus.ACTIVE)
        conn.commit()
    return CompactionResult(
        mode="rescue" if mode == "rescue" else "trigger",
        noted=noted,
        failed=failed,
        ms=int((time.monotonic() - t0) * 1000),
        model=s.providers.ollama.chat_model,
    )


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
    s = settings or get_settings()
    current = list(notes)
    first = tracker.compaction_candidates(history, current, keep_last=keep_last)
    res = (
        compact(conn, session_id, first, mode="rescue", keys=keys, settings=s)
        if first
        else CompactionResult(mode="rescue", model=s.providers.ollama.chat_model)
    )
    current = load_notes(conn, session_id, keys=keys) if first else current
    if still_overflows(current):
        rest = tracker.compaction_candidates(history, current, keep_last=0)
        if rest:
            more = compact(conn, session_id, rest, mode="rescue", keys=keys, settings=s)
            res = CompactionResult(
                mode="rescue",
                noted=sorted(res.noted + more.noted),
                failed=sorted(set(res.failed) | set(more.failed)),
                ms=res.ms + more.ms,
                model=more.model,
            )
            current = load_notes(conn, session_id, keys=keys)
    return res, current
