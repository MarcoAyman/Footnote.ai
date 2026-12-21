"""Ingestion interfaces (plan 5.1, 6, 9.4): the shapes every P2 builder reads and writes. Spine-owned.

Conventions (frozen at P2):
- Pages are 1-based PDF page indices (`pages.page`, "PDF p. 178"). `printed_page` is the number printed on the page
  (a string: "178", "iv", "A-3"), read from the running footer/header before it is removed.
- Boxes are PDF points with the origin at the top-left of the (rotation-normalised) page: (x0, y0, x1, y1).
- Document text = the normalised page texts joined by PAGE_SEP; a page text = its body elements joined by
  ELEMENT_SEP in reading order. Every char offset (tree nodes, chunks, word boxes) indexes this one string, so
  `chunk.text == doc_text[chunk.char_start:chunk.char_end]` holds for leaves and parents alike.
- Stage records: `input`/`output` hold counts, hashes and fingerprints only (they become the clear `traces.summary`
  of uploads); text samples live only in `detail` (encrypted for uploads, git-ignored `runs/` for the library).
  Notes and error columns hold codes from the closed enums below, never exception text.
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from footnote.settings import Settings

PAGE_SEP = "\f"
ELEMENT_SEP = "\n"
TRAIL_SEP = " › "  # contextual header for embedding: "BGB › … › § 573c › Abs. 1" (I7)
JOB_KIND_INGEST = "ingest"  # jobs.kind for session uploads
SHM_PREFIX = "footnote-"  # /dev/shm/footnote-<job>/ (4.4)


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- closed enums ----------------------------------------------------------------------------------


class Lane(StrEnum):
    """How a page is read (I1); `pages.lane` CHECK uses exactly these."""

    TEXT = "text"  # born-digital text layer, char boxes via pypdfium2 (core dep, runs in CI)
    LAYOUT = "layout"  # Docling layout model (columns, tables), word/line boxes
    OCR = "ocr"  # Docling OCR (RapidOCR, de+en), word/line boxes
    SKIP = "skip"  # blank page: listed, never hidden


class Family(StrEnum):
    """The profile's 12 families (data/profile/PROFILE.md). Library: from profile.csv; uploads: detected."""

    F1 = "F1"  # consolidated statute (gesetze-im-internet, DE + EN translation)
    F2 = "F2"  # gazette legal act (EU OJ, BGBl)
    F3 = "F3"  # court decision
    F4 = "F4"  # administrative guidance (BMF, UStAE, GoBD, ...)
    F5 = "F5"  # official form + Anleitung
    F6 = "F6"  # tax / number lookup table
    F7 = "F7"  # annual / financial / statistical report
    F8 = "F8"  # Mietspiegel
    F9 = "F9"  # model contract / template
    F10 = "F10"  # AGB / AVB terms
    F11 = "F11"  # brochure, guide, manual
    F12 = "F12"  # scanned historical document


class Chunker(StrEnum):
    LAW = "law"
    GENERIC = "generic"


FAMILY_CHUNKER: dict[Family, Chunker] = {
    Family.F1: Chunker.LAW,
    Family.F2: Chunker.LAW,
    Family.F3: Chunker.LAW,
    Family.F4: Chunker.LAW,
    **{f: Chunker.GENERIC for f in (Family.F5, Family.F6, Family.F7, Family.F8, Family.F9, Family.F10)},
    Family.F11: Chunker.GENERIC,
    Family.F12: Chunker.GENERIC,
}

# documents.doc_kind per family.
FAMILY_KIND: dict[Family, str] = {
    Family.F1: "statute",
    Family.F2: "gazette",
    Family.F3: "decision",
    Family.F4: "guidance",
    Family.F5: "form",
    Family.F6: "table",
    Family.F7: "report",
    Family.F8: "rent_index",
    Family.F9: "contract",
    Family.F10: "terms",
    Family.F11: "guide",
    Family.F12: "scan",
}

# Families gated at P2: coverage gap <= 0.5% (I5); section probe >= 99% on F1 (I6).
COVERAGE_GATED: frozenset[Family] = frozenset(
    {Family.F1, Family.F2, Family.F3, Family.F4, Family.F9, Family.F10}
)
PROBE_GATED: frozenset[Family] = frozenset({Family.F1})


class IngestError(StrEnum):
    """`documents.error_code` / `jobs.error_code` / failed-stage note. Closed: never exception text."""

    FETCH_MISSING = "fetch_missing"  # I0: manifest file not on disk
    PDF_ENCRYPTED = "pdf_encrypted"  # I1
    PDF_BROKEN = "pdf_broken"  # I1: unreadable by pypdfium2
    TOO_MANY_PAGES = "too_many_pages"  # I1: > ingest.max_pages
    TIME_LIMIT = "time_limit"  # any stage: > ingest.doc_time_limit_s
    CONVERT_FAILED = "convert_failed"  # I2: every lane failed on a page that has content
    EMPTY_DOCUMENT = "empty_document"  # I2/I4: no text at all after every lane
    LEAF_OVER_MAX = "leaf_over_max"  # I5: a leaf above chunking.leaf_hard_max_tokens (a bug)
    MODEL_UNAVAILABLE = "model_unavailable"  # I7: Ollama down, embed model missing or digest mismatch
    EMBED_BAD_VECTOR = "embed_bad_vector"  # I7: wrong dims, non-finite or norm check failed
    STORE_FAILED = "store_failed"  # I8: transaction rolled back
    CANCELLED = "cancelled"  # session deleted while the job ran
    INTERNAL_ERROR = "internal_error"  # anything else (note carries exception:<TypeName>)


class IngestWarning(StrEnum):
    """Codes in stage notes and `documents.warnings` ({code: count})."""

    FETCH_DRIFT = "fetch_drift"  # I0: sha256 differs from the manifest (indexed and marked)
    EMPTY_PAGE = "empty_page"  # I2: a page produced no text (listed)
    LANE_FALLBACK = "lane_fallback"  # I2: a lane failed and the next lane read the page
    NORMALISE_CHANGE_SHARE = "normalise_change_share"  # I3: a step changed more than its limit
    NO_NUMBERING = "no_numbering"  # I4: generic tree by font size
    COVERAGE_GAP = "coverage_gap"  # I5: gap above ingest.coverage_gap_warn
    PROBE_LOW = "probe_low"  # I6: section probe below ingest.probe_min_share
    LOCATOR_LOW = "locator_low"  # I6: locator check below ingest.locator_min_share
    NOT_SEARCHABLE = "not_searchable"  # I8: stored ready with searchable = false


class UnsearchableReason(StrEnum):
    """`documents.unsearchable_reason` for `ready, searchable = false` (5.1, 10.1)."""

    PII = "pii"  # B29: never chunked, embedded or sent anywhere
    HANDWRITING = "handwriting"  # C08, C20: OCR cannot read it


class FetchState(StrEnum):
    OK = "ok"
    DRIFT = "drift"
    MISSING = "missing"


# --- I0: the document to ingest --------------------------------------------------------------------


class DocSource(_M):
    """Who the document is. Library: one manifest row (+ profile family). Upload: the documents row."""

    document_id: str  # uuid str: library uuid5(sha256), upload uuid4
    scope: Literal["library", "session"]
    name: str  # file name (encrypted in documents.name_enc)
    sha256: str  # of the bytes actually read
    bytes: int
    doc_key: str | None = None  # manifest doc_id ("A01"); None for uploads
    rel_path: str | None = None  # manifest `path` under paths.corpus_dir; None for uploads
    title: str | None = None  # manifest title (library); metadata may refine it
    family: Family | None = None  # library: profile.csv; uploads: detected in I4/I6
    language: str = "de"
    searchable: bool = True
    unsearchable_reason: UnsearchableReason | None = None
    redistributable: Literal["yes", "no", "open-licence"] | None = None
    fetch: FetchState = FetchState.OK
    session_id: str | None = None


# --- I1: triage ------------------------------------------------------------------------------------


class PageTriage(_M):
    page: int = Field(ge=1)
    width: float
    height: float
    rotation: int = 0  # 0|90|180|270 as stored in the PDF
    chars: int  # extractable chars (pypdfium2)
    printable: float  # share of printable chars
    wordlike: float  # share of word-like tokens
    image_cover: float  # share of the page area covered by images
    columns: int = 1
    table_guess: bool = False
    lane: Lane


class TriageResult(_M):
    pages: list[PageTriage]
    lanes: dict[str, int]  # lane -> page count

    @property
    def page_count(self) -> int:
        return len(self.pages)


# --- I2: convert -----------------------------------------------------------------------------------


Box = tuple[float, float, float, float]  # x0, y0, x1, y1 (points, top-left origin)


class ElementKind(StrEnum):
    TEXT = "text"
    HEADING = "heading"
    LIST_ITEM = "list_item"
    TABLE = "table"  # text = rows joined by "\n", cells by " | " (atomic row records, 5.1 F6)
    CAPTION = "caption"
    FOOTNOTE = "footnote"
    PAGE_HEADER = "page_header"  # running header: removed by normalise
    PAGE_FOOTER = "page_footer"  # running footer: printed page read from it, then removed
    PAGE_NUMBER = "page_number"
    MARGIN = "margin"  # margin numbers (Rn., Rz.) attached by position in I4
    IMAGE = "image"  # no text; kept for the page map


class WordBox(_M):
    """One word (or word part) of an element: [start, end) into Element.text, plus its box."""

    start: int = Field(ge=0)
    end: int = Field(ge=0)
    box: Box


class Element(_M):
    page: int = Field(ge=1)
    order: int = Field(ge=0)  # reading order within the page
    kind: ElementKind
    text: str
    bbox: Box
    lane: Lane
    font: str | None = None
    size: float | None = None
    bold: bool = False
    words: list[WordBox] = Field(
        default_factory=list
    )  # word boxes (all lanes; text lane may add chars later)


class PageGeom(_M):
    page: int = Field(ge=1)
    width: float
    height: float
    lane: Lane  # the lane that finally read the page (after fallbacks)
    empty: bool = False


class ConvertResult(_M):
    pages: list[PageGeom]
    elements: list[Element]
    lane_seconds: dict[str, float] = Field(default_factory=dict)
    docling: dict[str, str] = Field(default_factory=dict)  # package version + model revisions (convert.json)


# --- I3: normalise ---------------------------------------------------------------------------------


class Edit(_M):
    """One normalisation edit, with the source position it came from (the edit ledger)."""

    step: str  # step name from config/normalise.yaml
    page: int
    order: int  # element order on that page (source element)
    src_start: int  # offsets into the source element text
    src_end: int
    replacement: str  # "" for a deletion


class NormaliseResult(_M):
    pages: list[PageGeom]
    elements: list[Element]  # cleaned; running headers/footers/page numbers removed
    printed_pages: dict[int, str | None]  # page -> printed page, read before removal
    edits: list[Edit] = Field(default_factory=list)
    step_counts: dict[str, int] = Field(default_factory=dict)


# --- I4: page map + tree ---------------------------------------------------------------------------


class PageSpan(_M):
    page: int = Field(ge=1)
    char_start: int = Field(ge=0)  # [start, end) of the page text inside the document text
    char_end: int = Field(ge=0)
    printed_page: str | None = None
    lane: Lane
    width: float
    height: float
    words: list[tuple[int, int, float, float, float, float]] = Field(default_factory=list)
    # (start, end, x0, y0, x1, y1) with start/end PAGE-LOCAL offsets: stored encrypted as pages.boxes_enc


class PageMap(_M):
    """Offset -> page. Built by `assemble`; the single source for chunk pages and quote boxes."""

    spans: list[PageSpan]

    def page_of(self, offset: int) -> int:
        """1-based page holding `offset` (a separator offset belongs to the page before it)."""
        lo, hi = 0, len(self.spans) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.spans[mid].char_start <= offset:
                lo = mid
            else:
                hi = mid - 1
        return self.spans[lo].page

    def pages_for(self, start: int, end: int) -> tuple[int, int]:
        """(page_start, page_end) of the span [start, end)."""
        return self.page_of(start), self.page_of(max(start, end - 1))

    def printed(self, page: int) -> str | None:
        return self.spans[page - 1].printed_page


class DocText(_M):
    text: str
    page_map: PageMap


def assemble(normalised: NormaliseResult) -> DocText:
    """Join cleaned elements into the document text + page map (the offset convention every stage uses).

    Body elements are joined by ELEMENT_SEP in (page, order); pages by PAGE_SEP. IMAGE elements carry no text and
    are skipped. Word boxes are re-based to page-local offsets.
    """
    by_page: dict[int, list[Element]] = {g.page: [] for g in normalised.pages}
    for el in normalised.elements:
        if el.kind is not ElementKind.IMAGE:
            by_page.setdefault(el.page, []).append(el)
    parts: list[str] = []
    spans: list[PageSpan] = []
    pos = 0
    for i, geom in enumerate(sorted(normalised.pages, key=lambda g: g.page)):
        if i:
            parts.append(PAGE_SEP)
            pos += len(PAGE_SEP)
        page_start = pos
        words: list[tuple[int, int, float, float, float, float]] = []
        for j, el in enumerate(sorted(by_page.get(geom.page, []), key=lambda e: e.order)):
            if j:
                parts.append(ELEMENT_SEP)
                pos += len(ELEMENT_SEP)
            local = pos - page_start
            words.extend((local + w.start, local + w.end, *w.box) for w in el.words)
            parts.append(el.text)
            pos += len(el.text)
        spans.append(
            PageSpan(
                page=geom.page,
                char_start=page_start,
                char_end=pos,
                printed_page=normalised.printed_pages.get(geom.page),
                lane=geom.lane,
                width=geom.width,
                height=geom.height,
                words=words,
            )
        )
    return DocText(text="".join(parts), page_map=PageMap(spans=spans))


class NodeKind(StrEnum):
    DOCUMENT = "document"
    PREAMBLE = "preamble"  # page-1 metadata block of a statute
    TOC = "toc"  # Inhaltsübersicht: duplicates headings, excluded from coverage
    EDITORIAL = "editorial"  # "(+++ ... +++)" notes, "(weggefallen)" stubs: chunked with flag `editorial`
    DIVISION = "division"  # Buch / Teil / Abschnitt / Titel / Untertitel / Kapitel (label says which)
    SECTION = "section"  # § n, Art. n, English "Section n"
    PARA = "para"  # Abs. (n) / English subsection (n)
    SENTENCE = "sentence"  # Satz (superscript markers)
    NUMBER = "number"  # Nr. 1.
    LETTER = "letter"  # Buchst. a) / aa)
    PART = "part"  # decision parts: Leitsatz, Tenor, Tatbestand, Entscheidungsgründe
    RN = "rn"  # Rn. / Rz. / Tz. paragraph
    CLAUSE = "clause"  # contract / terms clause or sub-clause
    ANLAGE = "anlage"  # annex: own namespace
    HEADING = "heading"  # generic tree by font size
    BLOCK = "block"  # generic paragraph
    TABLE = "table"


class TreeNode(_M):
    idx: int = Field(ge=0)  # position in TreeResult.nodes (document order); root = 0
    parent: int | None
    kind: NodeKind
    label: str  # as printed: "§ 573c", "(1)", "Section 573c", "Rn. 23", "Buch 2"
    number: str | None = None  # normalised number: "573c", "1", "23"
    title: str | None = None  # "Fristen der ordentlichen Kündigung"
    namespace: str = "main"  # "main" or "anlage-<n>" (Anlagen restart § numbering)
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)


class TreeResult(_M):
    doc: DocText
    nodes: list[TreeNode]
    family: Family | None  # library: from DocSource; uploads: detected here
    language: str
    numbered: bool  # False -> generic tree by font size (warn no_numbering)


# --- I5: chunks ------------------------------------------------------------------------------------


class Anchors(_M):
    """Mirrors chunks.anchor_* (clear columns, the anchor arm's keys)."""

    law: str | None = None  # law abbreviation held by this document: "BGB"
    section: str | None = None  # "573c" (§, Art. or English Section)
    para: str | None = None  # "1"
    sentence: str | None = None  # "2"
    rn: str | None = None  # "23"
    label: str | None = None  # display: "§ 573c Abs. 1 BGB", "Section 573c (1)", "Rn. 23"


class ChunkKind(StrEnum):
    LAW_PARA = "law_para"  # one Abs./subsection (or a Satz-split part of a long one)
    LAW_SECTION = "law_section"  # whole § without Absätze (leaf) or the § as parent
    RN = "rn"
    MARGIN_PARA = "margin_para"  # Rz./Tz. (F4)
    DECISION_PART = "decision_part"  # parent: Tenor / Tatbestand / Gründe
    CLAUSE = "clause"
    TABLE_ROWS = "table_rows"
    PROSE = "prose"  # generic ~300 words
    SECTION_PARENT = "section_parent"  # generic parent (heading section / table / clause)


class Chunk(_M):
    ordinal: int = Field(ge=0, le=99999)  # parents and leaves share one ordinal space, document order
    level: Literal["leaf", "parent"]
    kind: ChunkKind
    parent_ordinal: int | None = None  # leaves only
    text: str  # == doc_text[char_start:char_end]
    trail: list[str] = Field(default_factory=list)  # ["BGB", "Buch 2", ..., "§ 573c", "Abs. 1"]
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    page_start: int = Field(ge=1)
    page_end: int = Field(ge=1)
    printed_page: str | None = None  # printed page of page_start
    tokens: int = Field(ge=0)  # pinned chat tokenizer (memory.tokenizer_path)
    anchors: Anchors = Field(default_factory=Anchors)
    ref_laws: list[str] = Field(default_factory=list)  # laws cited, not held (filled in I6), sorted, unique
    flags: list[str] = Field(default_factory=list)  # editorial | anlage | toc | table | ocr | split, sorted

    def header(self) -> str:
        """Contextual header prepended for embedding (I7)."""
        return TRAIL_SEP.join(self.trail)


class CoverageAudit(_M):
    body_chars: int  # non-whitespace chars of the document text minus `excluded`
    covered_chars: int  # of those, inside at least one leaf
    gap_share: float  # 1 - covered/body (0 when body_chars == 0)
    excluded: dict[str, int] = Field(default_factory=dict)  # reason (toc, page_furniture) -> chars
    gaps: list[tuple[int, int]] = Field(default_factory=list)  # first 20 uncovered spans


class ChunkResult(_M):
    chunker: Chunker
    chunks: list[Chunk]
    coverage: CoverageAudit

    def leaves(self) -> list[Chunk]:
        return [c for c in self.chunks if c.level == "leaf"]


# --- I6: metadata + probe --------------------------------------------------------------------------


class DocMeta(_M):
    """Everything a citation needs at document level (documents.* columns)."""

    title: str | None = None
    family: Family | None = None
    doc_kind: str | None = None
    language: str = "de"
    law_abbr: str | None = None
    stand: str | None = None  # as printed: "zuletzt geändert durch Art. 6 G v. 23.7.2026 I Nr. 226"
    court: str | None = None
    case_no: str | None = None  # encrypted + HMAC in the store
    decided_on: str | None = None  # ISO date
    pages: int = 0


class ProbeResult(_M):
    applies: bool  # True for statutes (F1, F2, any family with numbered §/Section headings)
    sections_total: int = 0  # distinct (namespace, section) in the tree
    sections_found: int = 0  # looked up by anchor among the leaves, page checked against the tree
    share: float = 1.0
    misses: list[str] = Field(default_factory=list)  # first 20 "namespace:section"
    locator_total: int = 0  # leaves checked against `pdftotext -f p -l p`
    locator_ok: int = 0
    locator_share: float = 1.0
    locator_misses: list[int] = Field(default_factory=list)  # first 20 leaf ordinals


class MetadataResult(_M):
    meta: DocMeta
    chunks: list[Chunk]  # the I5 chunks with ref_laws and flags filled
    probe: ProbeResult


# --- I7: embed -------------------------------------------------------------------------------------


class EmbedResult(BaseModel):
    """Leaf vectors in leaf order (ordinals in `ordinals`). Not canonical JSON: saved as .npy for resume."""

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)

    model: str
    digest: str
    ordinals: list[int]
    vectors: Any  # numpy float32 array, shape (len(ordinals), embedding.dims), L2-normalised
    seconds: float = 0.0


# --- I8: store -------------------------------------------------------------------------------------


class StoreResult(_M):
    document_id: str
    status: Literal["ready", "failed"]
    searchable: bool
    pages: int
    leaves: int
    parents: int
    fingerprint: str | None  # index fingerprint (9.4) of this document; HMAC for uploads


# --- stage detail payloads (StageRecord.detail = <Detail>.model_dump(mode="json")) ------------------


class FetchDetail(_M):  # run-level stage0-fetch; rows also in fetch.jsonl
    total: int
    ok: int
    drift: list[str] = Field(default_factory=list)  # doc keys
    missing: list[str] = Field(default_factory=list)


class TriageDetail(_M):
    lanes: dict[str, int]
    pages: list[PageTriage]  # per page (triage.jsonl at run level)


class ConvertDetail(_M):
    lane_pages: dict[str, int]
    lane_seconds: dict[str, float]
    fallbacks: list[dict[str, Any]] = Field(default_factory=list)  # {"page", "from", "to", "code"}
    empty_pages: list[int] = Field(default_factory=list)
    docling: dict[str, str] = Field(default_factory=dict)  # version + model revisions


class NormaliseDetail(_M):
    steps: dict[str, int]  # step -> edits
    change_share: dict[str, float]  # step -> changed chars / total chars
    over_limit: list[str] = Field(default_factory=list)
    samples: dict[str, list[tuple[str, str]]] = Field(default_factory=dict)  # step -> 3 (before, after)
    printed_pages_read: int = 0


class TreeDetail(_M):
    numbered: bool
    family: str | None
    node_counts: dict[str, int]  # NodeKind -> n
    depth: int
    namespaces: list[str]
    outline: list[dict[str, Any]] = Field(default_factory=list)  # first 200 nodes: idx, kind, label, page


class ChunkDetail(_M):
    chunker: str
    leaves: int
    parents: int
    tokens: dict[str, int]  # leaf token stats: median, p95, max
    parent_tokens_max: int
    coverage: CoverageAudit
    samples: list[dict[str, Any]] = Field(default_factory=list)  # 3 leaves: ordinal, anchors, pages, preview


class MetadataDetail(_M):
    meta: DocMeta
    probe: ProbeResult
    ref_laws: dict[str, int] = Field(default_factory=dict)  # law -> leaves citing it


class EmbedDetail(_M):
    model: str
    digest: str
    count: int
    batches: int
    seconds: float
    norm_min: float
    norm_max: float
    max_input_tokens: int


class StoreDetail(_M):
    document_id: str
    status: str
    searchable: bool
    unsearchable_reason: str | None
    pages: int
    leaves: int
    parents: int
    fingerprint: str | None
    warnings: dict[str, int] = Field(default_factory=dict)


class AtlasDetail(_M):  # run-level stage9-atlas
    points: int
    documents: int
    seconds: float
    random_state: int
    n_neighbors: int
    min_dist: float


# --- stage table -----------------------------------------------------------------------------------


class StageSpec(_M):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: int
    name: str
    scope: Literal["run", "doc"]
    owner: str
    target: str | None  # "module:function" for per-document stages
    deps: tuple[int, ...] = ()  # per-document stages whose artefacts are passed in, in this order


STAGES: tuple[StageSpec, ...] = (
    StageSpec(index=0, name="fetch", scope="run", owner="spine", target=None),
    StageSpec(index=1, name="triage", scope="doc", owner="P2-A", target="footnote.ingest.triage:triage"),
    StageSpec(
        index=2,
        name="convert",
        scope="doc",
        owner="P2-A",
        target="footnote.ingest.convert:convert",
        deps=(1,),
    ),
    StageSpec(
        index=3,
        name="normalise",
        scope="doc",
        owner="P2-A",
        target="footnote.ingest.normalise:normalise",
        deps=(2,),
    ),
    StageSpec(
        index=4, name="tree", scope="doc", owner="P2-B", target="footnote.ingest.tree:build_tree", deps=(3,)
    ),
    StageSpec(
        index=5, name="chunk", scope="doc", owner="P2-B", target="footnote.ingest.chunk:chunk", deps=(4,)
    ),
    StageSpec(
        index=6,
        name="metadata",
        scope="doc",
        owner="P2-B",
        target="footnote.ingest.metadata:extract_metadata",
        deps=(4, 5),
    ),
    StageSpec(
        index=7, name="embed", scope="doc", owner="P2-C", target="footnote.ingest.embed:embed", deps=(6,)
    ),
    StageSpec(
        index=8, name="store", scope="doc", owner="P2-C", target="footnote.ingest.store:store", deps=(4, 6, 7)
    ),
    StageSpec(index=9, name="atlas", scope="run", owner="P2-C", target=None),
)
STAGE_BY_NAME: dict[str, StageSpec] = {s.name: s for s in STAGES}
DOC_STAGES: tuple[StageSpec, ...] = tuple(s for s in STAGES if s.scope == "doc")

# Artefact model per per-document stage (resume loads them back).
ARTEFACT_TYPES: dict[int, type[BaseModel]] = {
    1: TriageResult,
    2: ConvertResult,
    3: NormaliseResult,
    4: TreeResult,
    5: ChunkResult,
    6: MetadataResult,
    7: EmbedResult,
    8: StoreResult,
}


class IngestFailure(Exception):
    """Raised by a stage to fail the document with a closed code. The message is the code, nothing else."""

    def __init__(self, code: IngestError) -> None:
        super().__init__(code.value)
        self.code = code


@dataclass
class DocContext:
    """What every per-document stage receives first. Built by the pipeline; stages never build it.

    `pdf_path` is a real file for tools that need one (pypdfium2 may use `pdf` bytes instead): the corpus file for
    library documents, `<workdir>/doc.pdf` in /dev/shm for uploads. `workdir` is /dev/shm/footnote-<job>/ (also
    TMPDIR while convert runs); it is deleted in `finally` by the pipeline.
    """

    source: DocSource
    pdf: bytes
    pdf_path: Path
    workdir: Path
    settings: Settings
    job: str  # "<doc_key or doc8>-<run or job id>", used for temp names only
    run_dir: Path | None = None  # library runs only; uploads keep everything in memory + traces
    deadline: float = field(default_factory=lambda: time.monotonic() + 1800)

    def check_deadline(self) -> None:
        """Call between expensive steps; raises IngestFailure(time_limit) past ingest.doc_time_limit_s."""
        if time.monotonic() > self.deadline:
            raise IngestFailure(IngestError.TIME_LIMIT)


def warning_counts(notes: Iterable[str]) -> dict[str, int]:
    """Stage notes -> {warning code: n} for documents.warnings (non-warning notes are ignored)."""
    valid = {w.value for w in IngestWarning}
    out: dict[str, int] = {}
    for n in notes:
        code = n.split(":", 1)[0]
        if code in valid:
            out[code] = out.get(code, 0) + 1
    return dict(sorted(out.items()))
