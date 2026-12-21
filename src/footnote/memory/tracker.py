"""Q10 tracker: compact after a complete answer when the projected next request crosses the line (P4-C)."""

from __future__ import annotations

from collections.abc import Sequence

import yaml

from footnote.memory import tokens
from footnote.retrieve.model import HistoryTurn, Note, TrackerDecision, WindowBudget
from footnote.settings import Settings, get_settings
from footnote.types import TurnStatus

_COMPLETE = (TurnStatus.ANSWERED, TurnStatus.PARTIAL, TurnStatus.REFUSED)


def _noted(notes: Sequence[Note]) -> set[int]:
    """Seqs whose note is in force (a failed note leaves its turn full)."""
    return {n.turn_seq for n in notes if n.why_null_code is None and n.reply_gave}


def full_turns(history: Sequence[HistoryTurn], notes: Sequence[Note]) -> list[HistoryTurn]:
    """Answered/partial/refused turns without a note, oldest first (failed turns never re-sent)."""
    done = _noted(notes)
    return sorted(
        (t for t in history if TurnStatus(t.status) in _COMPLETE and t.seq not in done),
        key=lambda t: t.seq,
    )


def compaction_candidates(
    history: Sequence[HistoryTurn], notes: Sequence[Note], *, keep_last: int
) -> list[int]:
    """Seqs of full turns except the last `keep_last` answered ones (refused counts as complete; failed never)."""
    full = full_turns(history, notes)
    cut = len(full) - max(keep_last, 0)
    return [t.seq for t in full[:cut]] if cut > 0 else []


def render_notes(notes: Sequence[Note], settings: Settings | None = None) -> str:
    """Notes in force as the answer prompt shows them (answer.yaml notes_block + note_line); "" when none."""
    s = settings or get_settings()
    live = sorted((n for n in notes if n.why_null_code is None and n.reply_gave), key=lambda n: n.turn_seq)
    if not live:
        return ""
    with open(s.resolve(s.paths.prompts_dir) / "answer.yaml", encoding="utf-8") as fh:
        p = yaml.safe_load(fh)
    lines = [
        p["note_line"].format(
            turn=n.turn_seq,
            user_message=n.user_message,
            reply_gave=n.reply_gave,
            sources=", ".join(n.sources),
        )
        for n in live
    ]
    return p["notes_block"].format(notes="\n".join(lines))


def turn_tokens(turn: HistoryTurn, settings: Settings | None = None) -> int:
    """Estimated tokens of one full turn as re-sent (question + rendered answer, chat markers)."""
    return tokens.estimate_messages(
        [{"role": "user", "content": turn.question}, {"role": "assistant", "content": turn.answer}],
        settings=settings,
    )


def decide(
    *,
    system_tokens: int,
    history: Sequence[HistoryTurn],
    notes: Sequence[Note],
    budget: WindowBudget,
    keep_last: int,
    settings: Settings | None = None,
) -> TrackerDecision:
    """projected = system + rendered notes + full turns + budget.context_budget (estimates); compact when
    projected >= budget.line_tokens and there are candidates."""
    rendered = render_notes(notes, settings)
    notes_t = tokens.estimate(rendered, settings=settings) if rendered else 0
    turns_t = sum(turn_tokens(t, settings) for t in full_turns(history, notes))
    projected = system_tokens + notes_t + turns_t + budget.context_budget
    cands = compaction_candidates(history, notes, keep_last=keep_last)
    return TrackerDecision(
        projected=projected,
        line_tokens=budget.line_tokens,
        window=budget.window,
        compact=projected >= budget.line_tokens and bool(cands),
        candidates=cands if projected >= budget.line_tokens else [],
    )
