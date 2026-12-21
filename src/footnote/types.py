"""Shared types that cross module boundaries (spine-owned; builders request changes, never edit).

Holds: deterministic id helpers (plan 6, 10.8), the closed status enums stored in Postgres (6), the provider enum
(7.1), the stage record + envelope every stage writes and the glass box reads (5), the provider status shape
(7.2, 11.5) and the API error codes with their default HTTP status (11.5).
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# --- ids -----------------------------------------------------------------------------------------

# uuid5(NAMESPACE_DNS, "footnote.ai"). Frozen: changing it changes every library document id.
NS_FOOTNOTE = uuid.UUID("997eae5c-56c0-555f-9c4d-a75888e0ef6a")

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DISPLAY_ID_RE = re.compile(r"^([0-9a-f]{8}):(\d{5})$")
_KIND_RE = re.compile(r"^[a-z][a-z0-9-]*$")
_RUN_ID_RE = re.compile(r"^(\d{8}-\d{6})_([a-z][a-z0-9-]*)_([0-9a-f]+)$")


def library_document_id(sha256_hex: str) -> uuid.UUID:
    """Library documents: uuid5(NS_FOOTNOTE, sha256 of the file bytes, lowercase hex)."""
    h = sha256_hex.lower()
    if not _SHA256_RE.match(h):
        raise ValueError("expected a 64-char sha256 hex digest")
    return uuid.uuid5(NS_FOOTNOTE, h)


def new_random_id() -> uuid.UUID:
    """Sessions, uploaded documents, turns: uuid4."""
    return uuid.uuid4()


def chunk_display_id(document_id: uuid.UUID | str, ordinal: int) -> str:
    """Display id `<doc8>:<ordinal5>`: first 8 hex chars of the document uuid, ordinal zero-padded to 5."""
    if not 0 <= ordinal <= 99999:
        raise ValueError("ordinal out of range 0..99999")
    doc = uuid.UUID(str(document_id))
    return f"{doc.hex[:8]}:{ordinal:05d}"


def parse_chunk_display_id(display_id: str) -> tuple[str, int]:
    """`<doc8>:<ordinal5>` -> (doc8, ordinal). Raises ValueError on anything else."""
    m = _DISPLAY_ID_RE.match(display_id)
    if not m:
        raise ValueError("expected <doc8>:<ordinal5>")
    return m.group(1), int(m.group(2))


def make_run_id(kind: str, now: datetime | None = None, suffix: str | None = None, hex_len: int = 8) -> str:
    """Run id `YYYYMMDD-HHMMSS_<kind>_<hex>` (10.8). Time is UTC; suffix random unless given (tests)."""
    if not _KIND_RE.match(kind):
        raise ValueError("run kind must be lowercase [a-z0-9-]")
    ts = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    sfx = suffix if suffix is not None else secrets.token_hex((hex_len + 1) // 2)[:hex_len]
    if not re.fullmatch(r"[0-9a-f]+", sfx) or len(sfx) != hex_len:
        raise ValueError("run id suffix must be lowercase hex of hex_len chars")
    return f"{ts}_{kind}_{sfx}"


def parse_run_id(run_id: str) -> tuple[str, str, str]:
    """-> (timestamp, kind, hex). Raises ValueError on anything else."""
    m = _RUN_ID_RE.match(run_id)
    if not m:
        raise ValueError("expected YYYYMMDD-HHMMSS_<kind>_<hex>")
    return m.group(1), m.group(2), m.group(3)


def stage_dir_name(index: int, name: str) -> str:
    """`stageN-<name>` directory inside a run (5, 10.7)."""
    if index < 0 or not _KIND_RE.match(name):
        raise ValueError("bad stage index or name")
    return f"stage{index}-{name}"


def utc_now_iso() -> str:
    """ISO 8601 UTC with millisecond precision and a `Z` suffix: the one timestamp format in records and the API."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# --- providers -----------------------------------------------------------------------------------


class Provider(StrEnum):
    """Wire and DB value of a provider (sessions.provider, turns.provider). UI labels: Local / Cloud."""

    OLLAMA = "ollama"
    NVIDIA = "nvidia"


class ProviderChoice(StrEnum):
    """What a caller may ask for. `auto` exists only for the CLI over library documents (F4, 7.1)."""

    OLLAMA = "ollama"
    NVIDIA = "nvidia"
    AUTO = "auto"


_PROVIDER_ALIASES = {"local": "ollama", "cloud": "nvidia"}


def parse_provider_choice(value: str) -> ProviderChoice:
    """Accepts ollama|nvidia|auto and the UI words local|cloud (case-insensitive)."""
    v = value.strip().lower()
    return ProviderChoice(_PROVIDER_ALIASES.get(v, v))


class ProviderReason(StrEnum):
    """Why a provider or model is not usable (7.2). `ok` when available."""

    OK = "ok"
    NO_KEY = "no_key"
    KEY_INVALID = "key_invalid"
    RETIRED = "retired"
    THROTTLED = "throttled"
    BAD_REQUEST = "bad_request"  # other 4xx (400/413/422): this request or model is refused; not retried
    UNAVAILABLE = "unavailable"
    MODEL_MISSING = "model_missing"
    DIGEST_MISMATCH = "digest_mismatch"
    PARTIAL_OFFLOAD = "partial_offload"  # available, but a visible warning (7.2)
    PAUSED = "paused"  # never probed, and probes pause while the ingest lock exists (7.2)


class ProviderStatus(BaseModel):
    """One provider's probe result: produced by llm/probe.py, served by GET /api/v1/providers (11.5)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: Provider
    available: bool
    reason: ProviderReason
    chat_model: str | None
    context_tokens: int
    assumed: bool
    retired: tuple[str, ...] = ()
    probed_at: str | None = None  # utc_now_iso(); None = never probed
    full: bool = False  # True when this came from a full (one-token) probe


# --- stored status enums (CHECK constraints in migration 001 use exactly these values) ------------


class SessionStatus(StrEnum):
    ACTIVE = "active"
    COMPACTING = "compacting"
    DELETING = "deleting"


class DocumentScope(StrEnum):
    LIBRARY = "library"
    SESSION = "session"


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class TurnStatus(StrEnum):
    RUNNING = "running"
    ANSWERED = "answered"
    PARTIAL = "partial"
    REFUSED = "refused"
    FAILED = "failed"


class RefusalReason(StrEnum):
    CODE_LAW_NOT_IN_SCOPE = "code:law_not_in_scope"
    CODE_NO_EVIDENCE = "code:no_evidence"
    MODEL = "model"
    VERIFY_NONE_BACKED = "verify:none_backed"


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


# --- stage records (5) ---------------------------------------------------------------------------


class StageStatus(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAILED = "failed"
    SKIPPED = "skipped"


class StageRecord(BaseModel):
    """What every pipeline stage writes (ingest files, eval runs, encrypted turn traces).

    `input`/`output` hold counts, hashes and short previews; `notes` hold codes only; `detail` holds the
    larger stage-specific payload whose shape is fixed per stage at P2 (ingest) and P4 (query).
    """

    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=0)
    name: str
    status: StageStatus
    started_at: str
    ms: int = Field(ge=0)
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    detail: dict[str, Any] | None = None


class StageSubject(StrEnum):
    TURN = "turn"
    INGEST = "ingest"
    RUN = "run"


class StageEnvelope(BaseModel):
    """The one API shape the glass box reads for any subject (`/documents/{did}/trace`, Turn.stages, runs)."""

    model_config = ConfigDict(extra="forbid")

    subject: StageSubject
    subject_id: str
    stages: list[StageRecord] = Field(default_factory=list)


# --- API error codes (11.5) ----------------------------------------------------------------------


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "validation_error"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    NO_DOCUMENTS = "no_documents"
    COMPACTION_IN_PROGRESS = "compaction_in_progress"
    TURN_CAP_REACHED = "turn_cap_reached"
    SESSION_DELETING = "session_deleting"
    FILE_TOO_LARGE = "file_too_large"
    UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
    WINDOW_OVERFLOW = "window_overflow"
    INTERNAL_ERROR = "internal_error"
    PROVIDER_UNAVAILABLE = "provider_unavailable"
    MODEL_UNAVAILABLE = "model_unavailable"


# Default status per code. Two codes have a documented second status:
#   validation_error: 422 for body/schema errors, 400 for malformed requests (bad JSON, bad path id);
#   forbidden: 403 for Origin / CSRF header, 400 for a Host header outside the allow-list (4.5 test).
ERROR_HTTP_STATUS: dict[ErrorCode, int] = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.NO_DOCUMENTS: 409,
    ErrorCode.COMPACTION_IN_PROGRESS: 409,
    ErrorCode.TURN_CAP_REACHED: 409,
    ErrorCode.SESSION_DELETING: 409,
    ErrorCode.FILE_TOO_LARGE: 413,
    ErrorCode.UNSUPPORTED_MEDIA_TYPE: 415,
    ErrorCode.WINDOW_OVERFLOW: 422,
    ErrorCode.INTERNAL_ERROR: 500,
    ErrorCode.PROVIDER_UNAVAILABLE: 503,
    ErrorCode.MODEL_UNAVAILABLE: 503,
}
ERROR_ALT_STATUS: dict[ErrorCode, int] = {ErrorCode.VALIDATION_ERROR: 400, ErrorCode.FORBIDDEN: 400}


# --- turns (5.2 Q9, 11.5) ------------------------------------------------------------------------


class TurnOutcome(StrEnum):
    """`Turn.outcome`: the Q9 result of a finished turn (None while running or when failed)."""

    ANSWERED = "answered"
    PARTIAL = "partial"
    REFUSED = "refused"


TURN_FINAL: frozenset[TurnStatus] = frozenset(
    {TurnStatus.ANSWERED, TurnStatus.PARTIAL, TurnStatus.REFUSED, TurnStatus.FAILED}
)
"""Statuses that end polling (`GET /turns/{tid}`)."""
