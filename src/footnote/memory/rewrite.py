"""Q1 rewrite: a standalone query for follow-ups (P4-C)."""

from __future__ import annotations

import json
from collections.abc import Sequence

import yaml

from footnote.llm.fallback import Target, run_with_fallback
from footnote.retrieve.model import HistoryTurn, QueryCode, RewriteDetail
from footnote.settings import Settings, get_settings
from footnote.types import TurnStatus

_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["query"],
    "properties": {"query": {"type": "string", "minLength": 1}},
}
_MAX_TOKENS = 300


def rewrite(
    message: str,
    history: Sequence[HistoryTurn],
    *,
    targets: list[Target],
    seq: int | None,
    settings: Settings | None = None,
) -> RewriteDetail:
    """seq None or 1, or no answered turn -> not run (first_turn), query = message. Else one call on the session
    provider's targets with prompts/memory.yaml rewrite_* over the last memory.rewrite_turns answered turns
    (question + rendered answer); {"query": ...} parsed. Any failure -> rewrite_failed, query = message."""
    s = settings or get_settings()
    answered = sorted(
        (t for t in history if TurnStatus(t.status) in (TurnStatus.ANSWERED, TurnStatus.PARTIAL)),
        key=lambda t: t.seq,
    )[-s.memory.rewrite_turns :]
    if seq is None or seq <= 1 or not answered:
        return RewriteDetail(ran=False, code=QueryCode.FIRST_TURN, query=message)
    used = [t.seq for t in answered]
    try:
        with open(s.resolve(s.paths.prompts_dir) / "memory.yaml", encoding="utf-8") as fh:
            p = yaml.safe_load(fh)
        turns = "\n".join(
            p["rewrite_turn_line"].format(seq=t.seq, question=t.question, answer=t.answer) for t in answered
        )
        messages = [
            {"role": "system", "content": p["rewrite_system"]},
            {"role": "user", "content": p["rewrite_user"].format(turns=turns, message=message)},
        ]
        rf = {"type": "json_schema", "json_schema": {"name": "rewrite", "schema": _SCHEMA, "strict": True}}
        res, _ = run_with_fallback(
            targets,
            lambda t: {
                "messages": messages,
                "thinking": False,
                "response_format": rf,
                "max_tokens": _MAX_TOKENS,
            },
            settings=s,
        )
        query = json.loads(res.content)["query"].strip()
        if not query or len(query) > s.sessions.max_message_chars * 2:
            raise ValueError
    except Exception:  # noqa: BLE001  (any failure: the raw message is used; no text leaves in an error)
        return RewriteDetail(ran=True, code=QueryCode.REWRITE_FAILED, query=message, source_turns=used)
    return RewriteDetail(ran=True, query=query, source_turns=used, model=res.model)
