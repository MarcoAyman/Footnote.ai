"""The query pipeline Q0-Q10 and the background turn runner (P4-D). Stub: signatures fixed by the P4 spine.

`run_query` composes retrieve/ (P4-A), answer/ (P4-B) and memory/ (P4-C) and is shared by the turn runner,
POST /ask, `footnote ask` and the eval run (stateless when `req.session_id` is None: no DB writes, no memory).
`TurnRunner` executes stored turns in a thread pool (`api.turn_workers`), one session strictly in seq order, writes
one encrypted trace per stage (traces.insert: summary = counts/codes from rec.input/output/notes, payload = the full
StageRecord) and finishes the turn row (turns.finish), then runs the Q10 tracker / compaction.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from footnote.api.schemas import Memory, Turn
from footnote.retrieve.model import QueryRequest, QueryResult
from footnote.settings import Settings
from footnote.types import StageRecord


def run_query(
    req: QueryRequest,
    *,
    conn: Any,
    keys: Any,
    settings: Settings,
    on_stage: Callable[[StageRecord], None] | None = None,
    until: str | None = None,
) -> QueryResult:
    """Q0..Q9 (Q10 belongs to the runner). Every stage yields a StageRecord (index/name per QUERY_STAGES, detail per
    STAGE_DETAIL) passed to `on_stage` as soon as it ends; a refusal or failure records the remaining stages as
    `skipped`. `until` stops after the named stage (eval retrieval-only: "fuse"). QueryFailure -> status failed with
    its error code; any other exception -> failed internal_error, note `exception:<TypeName>`."""
    raise NotImplementedError("P4-D")


@dataclass
class LiveTurn:
    """In-process state of a running turn, served by GET /turns/{tid} until the traces are stored."""

    turn_id: uuid.UUID
    session_id: uuid.UUID
    stage: str | None = None
    stages: list[StageRecord] = field(default_factory=list)


class TurnRunner:
    def submit(self, session_id: uuid.UUID, turn_id: uuid.UUID) -> None:
        """Queue a stored `running` turn; returns at once (the route answers 202)."""
        raise NotImplementedError("P4-D")

    def live(self, turn_id: uuid.UUID) -> LiveTurn | None:
        raise NotImplementedError("P4-D")

    def recover(self, conn: Any) -> int:
        """At startup: turns left `running` by a dead process -> failed, error_code `interrupted`."""
        raise NotImplementedError("P4-D")

    def shutdown(self) -> None:
        raise NotImplementedError("P4-D")


def get_runner() -> TurnRunner:
    raise NotImplementedError("P4-D")


def turn_view(conn: Any, row: Any, *, keys: Any, live: LiveTurn | None) -> Turn:
    """TurnRow + decrypted traces (or `live`) -> Turn: stages, request/reply/checks/tokens/memory from the Q6/Q7/
    Q8/Q10 details, citations/answer from the row, timings_ms per stage, error {code, fixed message}."""
    raise NotImplementedError("P4-D")


def memory_view(conn: Any, session_id: uuid.UUID, *, keys: Any, settings: Settings) -> Memory:
    raise NotImplementedError("P4-D")


def on_startup(settings: Settings) -> None:
    """API lifespan start: TurnRunner.recover, then Bm25Store.build_library in a threadpool (non-blocking).
    No-op until P4-D builds it."""


def on_shutdown() -> None:
    """API lifespan end: TurnRunner.shutdown. No-op until P4-D builds it."""
