"""API request/response models (11.5). The API is the source of truth: web/src/api/schemas.ts follows these, checked
against real bodies recorded in web/src/api/__recorded__/ (docs/api/contract.md).

Turn lifecycle: `POST /sessions/{sid}/turns` validates Q0 (length, cap, compacting, deleting, scope) before storing
anything, inserts the turn row (`status = running`) and answers 202 `TurnAccepted`. The turn runner works in the
background, turns of one session strictly in `seq` order. `GET /turns/{tid}` returns `Turn`; while running, `stages`
holds the stage records finished so far and `stage` the one in progress; polling stops at a status in `TURN_FINAL`.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from footnote.retrieve.model import BoxPrecision, Citation, Note, QuoteBox
from footnote.types import (
    ErrorCode,
    Provider,
    ProviderChoice,
    ProviderStatus,
    RefusalReason,
    SessionStatus,
    StageRecord,
    TurnOutcome,
    TurnStatus,
)

__all__ = ["BoxPrecision", "Citation", "QuoteBox"]


class ErrorBody(BaseModel):
    code: ErrorCode
    message: str
    request_id: str
    details: list[dict] | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    git_sha: str | None
    db: Literal["ok", "down", "not_built"]
    providers: dict[str, ProviderStatus]
    embedder: Literal["ok", "missing", "unknown"]
    bm25_build_ms: int | None = None


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- providers -----------------------------------------------------------------------------------


class ProvidersResponse(BaseModel):
    providers: dict[str, ProviderStatus]  # keyed by Provider value


# --- sessions ------------------------------------------------------------------------------------


class SessionOut(BaseModel):
    id: uuid.UUID
    title: str
    provider: Provider
    thinking: bool
    status: SessionStatus
    created_at: str
    updated_at: str
    turn_count: int = 0
    document_count: int = 0


class SessionList(BaseModel):
    sessions: list[SessionOut]


class SessionCreate(_In):
    title: str | None = Field(default=None, min_length=1, max_length=200)  # None -> "Neue Sitzung"
    provider: Provider | None = None  # None -> sessions.default_provider
    thinking: bool | None = None


class SessionPatch(_In):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    provider: Provider | None = None
    thinking: bool | None = None


# --- turns ---------------------------------------------------------------------------------------


class TurnStart(_In):
    message: str = Field(min_length=1)  # > sessions.max_message_chars -> 422 validation_error before storage
    document_ids: list[uuid.UUID] | None = None  # must be a subset of the session's documents, else 404
    thinking: bool | None = None  # None -> the session's setting


class TurnAccepted(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    seq: int
    status: TurnStatus  # always running


class TurnError(BaseModel):
    code: str  # ErrorCode value
    message: str  # the fixed sentence for that code (api/errors.py)


class Turn(BaseModel):
    """One turn as the UI reads it: DB row + decrypted stage traces (Q0..Q10)."""

    id: uuid.UUID
    session_id: uuid.UUID
    seq: int
    status: TurnStatus
    stage: str | None = None  # stage in progress while running
    outcome: TurnOutcome | None = None
    refusal_reason: RefusalReason | None = None
    question: str
    rewrite: str | None = None
    answer: str | None = None
    unbacked: list[str] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    stages: list[StageRecord] = Field(default_factory=list)
    request: dict[str, Any] | None = None  # PromptDetail.request (Authorization masked)
    reply: dict[str, Any] | None = None  # GenerateDetail.reply
    checks: dict[str, Any] | None = None  # VerifyDetail
    tokens: dict[str, int | None] | None = None  # estimate, prompt_tokens, completion_tokens, room, window
    memory: dict[str, Any] | None = None  # StoreDetail (tracker + compaction)
    provider: Provider | None = None
    model: str | None = None
    fallback: dict[str, Any] | None = None  # {"hops": [FallbackHop]} when the turn fell back
    thinking: bool = False
    atlas_xy: tuple[float, float] | None = None
    timings_ms: dict[str, int] = Field(default_factory=dict)  # stage name -> ms, plus "total"
    error: TurnError | None = None
    created_at: str


class TurnList(BaseModel):
    turns: list[Turn]


# --- memory --------------------------------------------------------------------------------------


class MemoryNote(BaseModel):
    turn_seq: int
    text: str  # the note line exactly as it goes into the prompt
    user_message: str
    reply_gave: str
    sources: list[str] = Field(default_factory=list)
    created_at: str | None = None

    @classmethod
    def from_note(cls, note: Note, text: str, created_at: str | None) -> MemoryNote:
        return cls(
            turn_seq=note.turn_seq,
            text=text,
            user_message=note.user_message,
            reply_gave=note.reply_gave,
            sources=list(note.sources),
            created_at=created_at,
        )


class Memory(BaseModel):
    """GET /sessions/{sid}/memory: the MemoryPanel gauge (11.3)."""

    session_id: uuid.UUID
    provider: Provider
    window_tokens: int
    room_tokens: int | None
    projected_tokens: int | None  # system + notes + full turns + context budget; None before the first turn
    line: float  # trigger line as a share of the window
    line_tokens: int
    line_lowered: bool = False  # trigger_override_tokens is set
    context_budget_tokens: int
    notes: list[MemoryNote] = Field(default_factory=list)
    full_turns: list[int] = Field(default_factory=list)  # seqs re-sent in full
    compacting: bool


# --- documents: pages + chunks -------------------------------------------------------------------


class PageBox(QuoteBox):
    chunk_id: str | None = None


class PageMeta(BaseModel):
    document_id: uuid.UUID
    page: int
    printed_page: str | None
    width: float
    height: float
    boxes: list[PageBox] = Field(default_factory=list)  # for ?chunk=<id>&quote=<n> of a turn, else []
    box_precision: BoxPrecision


class ChunkOut(BaseModel):
    id: str  # <doc8>:<ordinal5>
    document_id: uuid.UUID
    ordinal: int
    level: Literal["leaf", "parent"]
    kind: str
    anchor: str
    path: list[str] = Field(default_factory=list)  # trail split on TRAIL_SEP
    page: int
    page_end: int
    printed_page: str | None
    section: str | None
    text: str
    tokens: int | None = None
    ref_laws: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


# --- stateless ask -------------------------------------------------------------------------------


class AskRequest(_In):
    question: str = Field(min_length=1)
    document_ids: list[uuid.UUID] | None = None  # library documents only
    provider: ProviderChoice | None = None  # None -> providers.cli_provider (auto)
    thinking: bool = False


class AskResponse(Turn):
    """Same shape as Turn without a session; `id`/`session_id`/`seq` are None."""

    id: uuid.UUID | None = None  # type: ignore[assignment]
    session_id: uuid.UUID | None = None  # type: ignore[assignment]
    seq: int | None = None  # type: ignore[assignment]
