"""Query-time interfaces (spine-owned, P4; builders request changes, never edit).

One file holds every shape that crosses a P4 module boundary: the query stage table Q0-Q10 (plan 5.2), the `detail`
payload each stage writes into its `StageRecord` (what the glass box shows, 11.3), the retrieval types (anchors,
scope, arm hits, fused hits, grade, selected passages), the answer types (model reply, citation checks, refusal
decision), the memory types (window budget, estimate, tracker decision, notes) and the request/result of one query.

Rules every P4 module follows:
- A stage sets `rec.detail = <XDetail>(...).model_dump(mode="json")`. `input`/`output` hold counts only (they become
  the clear `traces.summary`); `notes` hold `QueryCode` values (optionally `code:n` or `code:<arm>`). Text (question,
  passages, quotes, reply) lives only in `detail`, which is stored encrypted (`traces.payload_enc`).
- Every ranking breaks ties by `(score desc, chunk_id asc)`; `chunk_id` is the display id `<doc8>:<ordinal5>`.
- Exception text never reaches a detail, note, clear column or API error: raise `QueryFailure(ErrorCode.X)`.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from footnote.types import (
    ErrorCode,
    Provider,
    ProviderReason,
    RefusalReason,
    StageRecord,
    StageStatus,
    TurnStatus,
)

# --- stage table (5.2) ---------------------------------------------------------------------------


@dataclass(frozen=True)
class QueryStageSpec:
    index: int
    name: str
    blocks: tuple[str, ...]  # glass-box blocks fed by this stage (11.3)


QUERY_STAGES: tuple[QueryStageSpec, ...] = (
    QueryStageSpec(0, "intake", ("ASK",)),
    QueryStageSpec(1, "rewrite", ("REWRITE",)),
    QueryStageSpec(2, "anchors", ("FILTERS",)),
    QueryStageSpec(3, "search", ("SEARCH",)),
    QueryStageSpec(4, "fuse", ("FUSE",)),
    QueryStageSpec(5, "select", ("SELECT", "CONTEXT")),
    QueryStageSpec(6, "prompt", ("WINDOW", "REQUEST")),
    QueryStageSpec(7, "generate", ("REPLY", "TOKENS")),
    QueryStageSpec(8, "verify", ("CHECKS",)),
    QueryStageSpec(9, "refuse", ("REFUSED",)),
    QueryStageSpec(10, "store", ("STORE", "TRACKER", "COMPACTION")),
)
QUERY_STAGE_BY_NAME: dict[str, QueryStageSpec] = {s.name: s for s in QUERY_STAGES}


class QueryCode(StrEnum):
    """Closed codes for stage notes, `skipped` reasons and clear summaries (never free text)."""

    FIRST_TURN = "first_turn"  # Q1 not run (seq 1 or stateless ask)
    REWRITE_FAILED = "rewrite_failed"  # Q1 failed -> raw message used
    LAW_NOT_IN_SCOPE = "law_not_in_scope"  # Q2 code refusal
    NO_LAW_NAMED = "no_law_named"
    ARM_FAILED = "arm_failed"  # `arm_failed:<arm>`
    ARM_SKIPPED = "arm_skipped"  # anchor arm without anchors
    GRADE_NONE = "grade_none"  # Q4 code refusal
    GRADE_LOW = "grade_low"
    OVER_BUDGET = "over_budget"  # Q5 block did not fit
    SAME_BLOCK = "same_block"  # Q5 leaf already inside an earlier block
    WINDOW_RESCUE = "window_rescue"  # Q6 overflow rescue ran
    WINDOW_OVERFLOW = "window_overflow"
    FALLBACK = "fallback"  # Q7 cloud -> local
    SCHEMA_REPAIRED = "schema_repaired"
    SCHEMA_FAILED = "schema_failed"
    TRUNCATION_GUARD = "truncation_guard"  # vendor prompt_tokens > room
    SOURCE_MISSING = "source_missing"  # Q8 citation names no given passage
    NOT_VERBATIM = "not_verbatim"
    TOO_SHORT = "too_short"  # < min_quote_words and not the whole leaf
    NOT_COVERED = "not_covered"  # the model said the passages do not answer
    NONE_BACKED = "none_backed"
    COMPACTED = "compacted"  # Q10 notes written
    NOTE_FAILED = "note_failed"
    NOTES_OFF = "notes_off"  # Ollama down: no notes, turns stay full
    INTERRUPTED = "interrupted"  # API restarted while the turn was running


class QueryFailure(Exception):
    """A stage cannot go on. Carries only a closed code; the runner maps it to the turn's `error_code`."""

    def __init__(self, code: ErrorCode, note: QueryCode | None = None) -> None:
        super().__init__(code.value)
        self.code = code
        self.note = note


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


Lang = Literal["de", "en"]

# --- Q2 anchors + scope --------------------------------------------------------------------------


class LawMention(_M):
    """A law named in the query, resolved through config/lexicon.yaml."""

    abbr: str  # canonical lexicon key, e.g. "StGB"
    surface: str  # as written ("Strafgesetzbuch", "stgb")
    start: int
    end: int
    via: Literal["abbr", "alias"]
    after_trigger: bool  # directly after §, Art., Section


class Anchor(_M):
    """An exact reference in the query (§ / Art. / Section, Rn., Az.)."""

    kind: Literal["section", "article", "rn", "az"]
    law: str | None = None  # canonical abbr when the reference names one
    section: str | None = None  # "573c"
    para: str | None = None  # Abs. / subsection
    sentence: str | None = None  # Satz
    rn: str | None = None
    az: str | None = None  # normalised case number; matched only via documents.case_no_hmac
    label: str  # display, same style as chunks.anchor_label ("§ 573c Abs. 1 BGB", "Rn. 23")
    start: int
    end: int


class QueryAnchors(_M):
    laws: list[LawMention] = Field(default_factory=list)
    anchors: list[Anchor] = Field(default_factory=list)


class Scope(_M):
    """The documents one query may search: searchable + ready only, sorted by id."""

    library_only: bool
    document_ids: list[uuid.UUID]
    unsearchable_ids: list[uuid.UUID] = Field(default_factory=list)  # in scope but searchable = false
    not_ready_ids: list[uuid.UUID] = Field(default_factory=list)  # queued / processing / failed
    held_laws: list[str] = Field(default_factory=list)  # documents.law_abbr, sorted unique (uppercase)
    cited_laws: list[str] = Field(default_factory=list)  # union of chunks.ref_laws, sorted unique (uppercase)


class LawStatus(StrEnum):
    HELD = "held"
    CITED = "cited"
    MISSING = "missing"


class LawCheck(_M):
    abbr: str
    status: LawStatus
    held_by: int  # documents in scope holding it
    cited_by: int  # documents in scope citing it


class RefusalDecision(_M):
    """A code-level (Q2, Q4) or final (Q9) refusal."""

    refuse: bool
    reason: RefusalReason | None = None
    stage: int  # 2, 4, 8 or 9
    codes: list[str] = Field(default_factory=list)  # e.g. ["law_not_in_scope:STGB"]


# --- Q3 arms, Q4 fuse + grade --------------------------------------------------------------------


class ArmName(StrEnum):
    ANCHOR = "anchor"
    BM25 = "bm25"
    DENSE = "dense"


@dataclass(frozen=True)
class ChunkFacts:
    """In-RAM facts per leaf, held by the BM25 store (never persisted): fuse merges identical text with them."""

    chunk_id: str
    document_id: uuid.UUID
    ordinal: int
    law: str | None  # documents.law_abbr
    stand: str | None  # documents.stand
    text_sha256: str  # of the normalised leaf text
    anchor_label: str | None


class ArmHit(_M):
    chunk_id: str
    document_id: uuid.UUID
    ordinal: int
    rank: int = Field(ge=1)
    score: float  # anchor: 1.0 exact / 0.5 law-less; bm25: BM25; dense: cosine
    matched: list[str] = Field(default_factory=list)  # anchor: labels; bm25: matched stems; dense: []


class ArmResult(_M):
    arm: ArmName
    status: StageStatus  # ok | failed | skipped
    ms: int = Field(ge=0)
    searched: int = 0  # leaves in scope this arm looked at
    hits: list[ArmHit] = Field(default_factory=list)  # top_k_per_arm, rank order
    code: str | None = None  # QueryCode when failed / skipped


class AlsoAt(_M):
    """A leaf with identical text in the same (law, Stand) merged into a fused hit."""

    chunk_id: str
    document_id: uuid.UUID
    anchor_label: str | None


class FusedHit(_M):
    chunk_id: str
    document_id: uuid.UUID
    ordinal: int
    rank: int = Field(ge=1)
    score: float  # weighted RRF: sum over arms of weight / (k + rank)
    ranks: dict[ArmName, int] = Field(default_factory=dict)  # arms that returned it
    contributions: dict[ArmName, float] = Field(default_factory=dict)
    cosine: float | None = None  # dense score when the dense arm returned it
    also_at: list[AlsoAt] = Field(default_factory=list)


class Grade(StrEnum):
    OK = "ok"
    LOW = "low"
    NONE = "none"


class GradeResult(_M):
    grade: Grade
    signal: float | None  # best dense cosine among the fused top `fused_top_k`
    anchor_hit: bool  # an anchor-arm hit in the fused top `fused_top_k` -> ok
    ok_min: float
    low_min: float


# --- Q5 select -----------------------------------------------------------------------------------


class Passage(_M):
    """One context block `[S<n>]`. `text == doc.text[char_start:char_end]` of its document (P2 decision P1)."""

    label: str  # "S1".."Sn" in block order (= fused rank order of the first leaf in the block)
    chunk_id: str  # the block's chunk (a parent when one fits, else the leaf)
    leaf_ids: list[str]  # fused leaves inside this block, rank order
    document_id: uuid.UUID
    level: Literal["leaf", "parent"]
    text: str
    char_start: int
    char_end: int
    page_start: int
    page_end: int
    printed_page: str | None = None
    anchor_label: str | None = None
    trail: str | None = None
    title: str | None = None
    file: str
    tokens: int
    fused_rank: int
    score: float | None = None  # fused RRF score of the block's first leaf / the top fused score (0..1)
    anchor_section: str | None = None  # chunks.anchor_section of the block chunk


class SkippedBlock(_M):
    chunk_id: str
    code: QueryCode  # over_budget | same_block


# --- Q6/Q7 answer --------------------------------------------------------------------------------


class AnswerSentence(_M):
    text: str
    cites: list[int] = Field(default_factory=list)


class AnswerCitation(_M):
    n: int = Field(ge=1)
    source: str  # "S<k>"
    quote: str


class ModelAnswer(_M):
    """The model reply, validated against config/answer.schema.json."""

    status: Literal["answered", "not_covered"]
    language: Lang
    sentences: list[AnswerSentence] = Field(default_factory=list)
    citations: list[AnswerCitation] = Field(default_factory=list)
    reason: str | None = None  # not_covered only


BoxPrecision = Literal["word", "line", "block", "page"]


class QuoteBox(_M):
    """A highlight box as fractions of the page size, top-left origin (from pages.boxes_enc word boxes)."""

    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(ge=0, le=1)
    h: float = Field(ge=0, le=1)
    page: int | None = Field(default=None, ge=1)  # 1-based PDF page the box is on


class Citation(_M):
    """A verified citation as the API serves it (Turn.citations, 11.5). Built by answer/render.py."""

    n: int = Field(ge=1)
    document_id: uuid.UUID
    file: str
    title: str | None = None
    anchor: str  # chunks.anchor_label, else "S. <printed page or page>"
    page: int = Field(ge=1)
    page_end: int = Field(ge=1)
    printed_page: str | None = None
    section: str | None = None  # chunks.anchor_section
    quote: str
    verified: bool
    chunk_id: str
    boxes: list[QuoteBox] = Field(default_factory=list)
    box_precision: BoxPrecision
    score: float | None = None  # fused RRF score of the block's first leaf, scaled to 0..1 by the top hit


class FallbackHop(_M):
    from_provider: Provider
    from_model: str
    to_provider: Provider
    to_model: str
    reason: ProviderReason


# --- memory (8) ----------------------------------------------------------------------------------


class WindowBudget(_M):
    provider: Provider
    window: int  # context tokens of the model for the next call
    output_reserve: int  # = max_tokens
    thinking_reserve: int  # 0 when thinking is off
    room: int  # window - output_reserve - thinking_reserve
    context_budget: int  # memory.context_budget_tokens for this provider / thinking
    line_tokens: int  # trigger line (70% of the window, or trigger_override_tokens)
    line_share: float
    lowered: bool  # trigger_override_tokens is set (the UI labels it)


class TokenEstimate(_M):
    """Pinned-tokenizer estimate x estimate_factor, per part of the request."""

    system: int
    notes: int
    turns: int
    context: int
    question: int
    total: int
    factor: float


class HistoryTurn(_M):
    """An earlier answered/partial/refused turn as re-sent: question + rendered answer with labels only."""

    seq: int
    question: str
    answer: str
    status: TurnStatus


class Note(_M):
    """A compaction note (config/note.schema.json); `sources` are attached by code, never by the model."""

    turn_seq: int
    user_message: str  # verbatim
    reply_gave: str  # <= memory.note_reply_max_words words
    sources: list[str] = Field(default_factory=list)  # citation labels of that turn
    model: str | None = None
    why_null_code: str | None = None  # set when the note call failed (the turn then stays full)


class TrackerDecision(_M):
    projected: int  # system + notes + full turns + context_budget (estimated)
    line_tokens: int
    window: int
    compact: bool
    candidates: list[int] = Field(default_factory=list)  # seqs that would get a note


class CompactionResult(_M):
    mode: Literal["trigger", "rescue"]
    noted: list[int] = Field(default_factory=list)  # seqs that got a note, oldest first
    failed: list[int] = Field(default_factory=list)
    ms: int = 0
    model: str | None = None


# --- stage details (what each StageRecord.detail holds) ------------------------------------------


class IntakeDetail(_M):  # Q0 ASK
    chars: int
    language: Lang
    seq: int | None  # None for stateless ask
    provider: Provider
    thinking: bool
    scope_count: int


class RewriteDetail(_M):  # Q1 REWRITE
    ran: bool
    code: QueryCode | None = None  # first_turn | rewrite_failed
    query: str  # the query used downstream (raw message when not run / failed)
    source_turns: list[int] = Field(default_factory=list)
    model: str | None = None


class FiltersDetail(_M):  # Q2 FILTERS
    anchors: QueryAnchors
    scope: Scope
    law_checks: list[LawCheck] = Field(default_factory=list)
    refusal: RefusalDecision | None = None


class SearchDetail(_M):  # Q3 SEARCH
    arms: list[ArmResult]
    query_stems: list[str] = Field(default_factory=list)
    embed_ms: int = 0


class FuseDetail(_M):  # Q4 FUSE
    rrf_k: int
    weights: dict[ArmName, float]
    fused: list[FusedHit]  # top_k_per_arm at most
    grade: GradeResult
    refusal: RefusalDecision | None = None
    atlas_xy: tuple[float, float] | None = None  # centroid of the fused top-k leaves in the atlas


class SelectDetail(_M):  # Q5 SELECT, CONTEXT
    budget_tokens: int
    used_tokens: int
    passages: list[Passage]
    skipped: list[SkippedBlock] = Field(default_factory=list)


class PromptDetail(_M):  # Q6 WINDOW, REQUEST
    window: WindowBudget
    estimate: TokenEstimate
    fits: bool
    rescue: CompactionResult | None = None
    request: dict[str, Any]  # {url, headers (Authorization masked), body}: the exact body sent


class GenerateDetail(_M):  # Q7 REPLY, TOKENS
    provider: Provider
    model: str
    fallback: list[FallbackHop] = Field(default_factory=list)
    reply: dict[str, Any] | None  # parsed ModelAnswer (after repair) or None when failed
    raw: str | None = None  # raw content when it did not parse
    reasoning: str | None = None  # kept apart, never re-sent
    repaired: bool = False
    estimate: int  # TokenEstimate.total of the request actually sent
    prompt_tokens: int | None = None  # vendor count
    completion_tokens: int | None = None
    room: int
    calibration: float | None = None  # prompt_tokens / estimate


class CitationCheck(_M):
    n: int
    source: str
    chunk_id: str | None
    found: bool  # the source label exists
    verbatim: bool  # after normalisation (answer/verify.normalise)
    words: int
    whole_leaf: bool
    page: int | None = None
    page_end: int | None = None
    char_start: int | None = None  # document offsets of the quote
    char_end: int | None = None
    box_precision: BoxPrecision | None = None
    boxes: int = 0
    code: QueryCode | None = None  # why it was cut


class SentenceCheck(_M):
    text: str
    cites: list[int]
    backed: bool  # at least one of its citations survived


class VerifyDetail(_M):  # Q8 CHECKS
    checks: list[CitationCheck]
    sentences: list[SentenceCheck]
    backed: int
    cut: int


class RefuseDetail(_M):  # Q9 REFUSED
    outcome: Literal["answered", "partial", "refused"]
    decision: RefusalDecision


class StoreDetail(_M):  # Q10 STORE, TRACKER, COMPACTION
    stored: bool
    tracker: TrackerDecision | None = None
    compaction: CompactionResult | None = None


STAGE_DETAIL: dict[str, type[_M]] = {
    "intake": IntakeDetail,
    "rewrite": RewriteDetail,
    "anchors": FiltersDetail,
    "search": SearchDetail,
    "fuse": FuseDetail,
    "select": SelectDetail,
    "prompt": PromptDetail,
    "generate": GenerateDetail,
    "verify": VerifyDetail,
    "refuse": RefuseDetail,
    "store": StoreDetail,
}

# --- one query: request and result ---------------------------------------------------------------


class QueryRequest(_M):
    """Input of `api.turns_runner.run_query` (turn runner, POST /ask, CLI ask, eval)."""

    question: str
    provider: Provider
    thinking: bool = False
    session_id: uuid.UUID | None = None  # None = stateless library ask
    seq: int | None = None
    document_ids: list[uuid.UUID] | None = None  # None = whole session / whole library
    history: list[HistoryTurn] = Field(default_factory=list)  # full turns (not compacted), oldest first
    notes: list[Note] = Field(default_factory=list)  # oldest first
    eval_mode: bool = False  # fallback none, model walk off (7.3)
    model: str | None = None  # eval pin


class QueryResult(BaseModel):
    """Output of one query. `stages` are the StageRecords Q0..Q10 (skipped ones included)."""

    model_config = ConfigDict(extra="forbid")

    status: TurnStatus  # answered | partial | refused | failed
    refusal_reason: RefusalReason | None = None
    language: Lang
    query: str  # after Q1
    answer: str | None = None  # rendered text with [n] markers
    unbacked: list[str] = Field(default_factory=list)  # sentences moved to "not from your documents"
    citations: list[Citation] = Field(default_factory=list)
    passages: list[Passage] = Field(default_factory=list)
    stages: list[StageRecord] = Field(default_factory=list)
    provider: Provider
    model: str | None = None
    fallback: list[FallbackHop] = Field(default_factory=list)
    reasoning: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    est_tokens: int | None = None
    latency_ms: int = 0
    error_code: ErrorCode | None = None
    atlas_xy: tuple[float, float] | None = None
