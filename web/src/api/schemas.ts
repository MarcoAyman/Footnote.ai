/**
 * zod schemas for the local API v1 (plan 11.5) and the web snapshot files (11.6).
 *
 * Mirrors `docs/api/contract.md` (conventions, error and stage envelopes) and `src/footnote/types.py` (enums,
 * StageRecord, StageEnvelope, ProviderStatus, ErrorCode). Unknown fields are ignored (zod strips them), so an
 * additive API change never breaks the console. Enums stay closed on purpose: a new value fails `make contract-check`
 * instead of rendering wrong.
 *
 * Shape status: FIXED = frozen by P1 (health, errors, stage envelope, enums). P4 = provisional until P4 records real
 * bodies into `src/api/__recorded__/`; then the contract check decides and these schemas follow the recording.
 * P6 = snapshot files, provisional until `make export` writes the real ones.
 */
import * as z from 'zod/mini';

// zod/mini (functional API) instead of the chained build: same validation, about 20 kB less gzipped JS on every route.
const opt = z.optional;
const nullable = z.nullable;
const nullish = z.nullish;
const def = z._default;
const intMin = (n: number) => z.int().check(z.gte(n));
const strRe = (re: RegExp, message: string) => z.string().check(z.regex(re, message));

// ---------- primitives (FIXED) ----------

/** ISO 8601 UTC with a `Z` suffix (the API writes milliseconds). */
export const IsoUtc = z.iso.datetime({ offset: false });
export const Uuid = z.uuid();
/** Chunk display id `<doc8>:<ordinal5>`, e.g. `3fa85f64:00012`. */
export const ChunkId = strRe(/^[0-9a-f]{8}:\d{5}$/, 'expected <doc8>:<ordinal5>');
/** Scores are 0..1. */
export const Score = z.number().check(z.gte(0), z.lte(1));
/** PDF pages are 1-based. */
export const PageNo = intMin(1);
export const RequestId = strRe(/^[0-9a-f]{32}$/, 'expected a 32-char hex request id');

// ---------- enums (FIXED, types.py) ----------

export const Provider = z.enum(['ollama', 'nvidia']);
export const ProviderChoice = z.enum(['ollama', 'nvidia', 'auto']);
export const ProviderReason = z.enum([
  'ok',
  'no_key',
  'key_invalid',
  'retired',
  'throttled',
  'bad_request',
  'unavailable',
  'model_missing',
  'digest_mismatch',
  'partial_offload',
  'paused',
]);
export const SessionStatus = z.enum(['active', 'compacting', 'deleting']);
export const DocumentScope = z.enum(['library', 'session']);
export const DocumentStatus = z.enum(['queued', 'processing', 'ready', 'failed']);
export const TurnStatus = z.enum(['running', 'answered', 'partial', 'refused', 'failed']);
export const RefusalReason = z.enum(['code:law_not_in_scope', 'code:no_evidence', 'model', 'verify:none_backed']);
export const StageStatus = z.enum(['ok', 'warn', 'failed', 'skipped']);
export const StageSubject = z.enum(['turn', 'ingest', 'run']);
export const ErrorCode = z.enum([
  'validation_error',
  'forbidden',
  'not_found',
  'no_documents',
  'compaction_in_progress',
  'turn_cap_reached',
  'session_deleting',
  'file_too_large',
  'unsupported_media_type',
  'window_overflow',
  'internal_error',
  'provider_unavailable',
  'model_unavailable',
]);

/** Final turn statuses: polling stops at any of these. */
export const FINAL_TURN_STATUSES = ['answered', 'partial', 'refused', 'failed'] as const;

// ---------- error envelope (FIXED, contract.md) ----------

export const ValidationDetail = z.object({
  loc: z.array(z.union([z.string(), z.int()])),
  type: z.string(),
});

export const ErrorBody = z.object({
  code: ErrorCode,
  message: z.string(),
  request_id: z.string(),
  details: nullish(z.array(ValidationDetail)),
});

export const ErrorEnvelope = z.object({ error: ErrorBody });

// ---------- stage envelope (FIXED, types.py StageRecord / StageEnvelope) ----------

export const StageRecord = z.object({
  index: intMin(0),
  name: z.string(),
  status: StageStatus,
  started_at: IsoUtc,
  ms: intMin(0),
  input: def(z.record(z.string(), z.unknown()), {}),
  output: def(z.record(z.string(), z.unknown()), {}),
  /** Codes only, never free text. */
  notes: def(z.array(z.string()), []),
  /** Stage-specific payload; its shape is fixed per stage at P2 (ingest) and P4 (query). */
  detail: nullish(z.record(z.string(), z.unknown())),
});

export const StageEnvelope = z.object({
  subject: StageSubject,
  subject_id: z.string(),
  stages: def(z.array(StageRecord), []),
});

// ---------- providers (ProviderStatus FIXED; list wrapper P4) ----------

export const ProviderStatus = z.object({
  provider: Provider,
  available: z.boolean(),
  reason: ProviderReason,
  chat_model: nullable(z.string()),
  context_tokens: intMin(0),
  assumed: z.boolean(),
  retired: def(z.array(z.string()), []),
  probed_at: def(nullable(IsoUtc), null),
  full: def(z.boolean(), false),
});

/** GET /providers, POST /providers/probe (P4, recorded): keyed by provider. */
export const ProvidersResponse = z.object({ providers: z.record(z.string(), ProviderStatus) });
export const ProbeRequest = z.object({ full: opt(z.boolean()) });

// ---------- health (FIXED, api/schemas.py HealthResponse) ----------

export const Health = z.object({
  status: z.enum(['ok', 'degraded']),
  version: z.string(),
  git_sha: nullable(z.string()),
  db: z.enum(['ok', 'down', 'not_built']),
  providers: z.record(z.string(), ProviderStatus),
  embedder: z.enum(['ok', 'missing', 'unknown']),
  bm25_build_ms: nullish(intMin(0)),
});

// ---------- library (P4) ----------

/** The manifest's redistribution flag: `open-licence` texts may be mirrored with their licence, `no` is fetch-only. */
export const Redistributable = z.enum(['yes', 'no', 'open-licence']);

/** One library document as `GET /library` serves it (the API's DocumentOut) plus the manifest fields a snapshot adds. */
const LibraryDocumentBody = z.object({
  id: Uuid,
  /** File name (the API calls it `name`). */
  name: z.string(),
  title: nullish(z.string()),
  family: nullish(z.string()),
  language: z.string(),
  law_abbr: nullish(z.string()),
  stand: nullish(z.string()),
  pages: nullish(intMin(0)),
  status: opt(DocumentStatus),
  searchable: def(z.boolean(), true),
  /** Manifest fields: not in the API body yet (null there), written by `make export` into library.json. */
  licence: nullish(z.string()),
  redistributable: nullish(Redistributable),
  source_url: nullish(z.string()),
  /** Pages per triage lane (text, ocr, ...). */
  lanes: def(z.record(z.string(), intMin(0)), {}),
  /** Extraction drift against the reference, 0..1; null when not measured. */
  drift: nullish(z.number().check(z.gte(0), z.lte(1))),
});

/** Views read `file`, a non-null `title`, `family` and `licence` ('' when unknown) and a page count. */
export const LibraryDocument = z.pipe(
  LibraryDocumentBody,
  z.transform((d) => ({ ...d, file: d.name, title: d.title ?? d.name, family: d.family ?? '', licence: d.licence ?? '', pages: d.pages ?? 0 })),
);

export const Library = z.object({ documents: z.array(LibraryDocument) });

// ---------- sessions (P4) ----------

export const Session = z.object({
  id: Uuid,
  title: z.string(),
  provider: Provider,
  thinking: z.boolean(),
  status: SessionStatus,
  created_at: IsoUtc,
  updated_at: IsoUtc,
  turn_count: def(intMin(0), 0),
  document_count: def(intMin(0), 0),
});

export const SessionList = z.object({ sessions: z.array(Session) });
export const SessionCreate = z.object({
  title: opt(z.string().check(z.minLength(1), z.maxLength(200))),
  provider: opt(Provider),
  thinking: opt(z.boolean()),
});
export const SessionPatch = SessionCreate;

// ---------- documents (P4) ----------

export const Document = z.object({
  id: Uuid,
  scope: DocumentScope,
  /** File name as uploaded or as in the library. */
  name: z.string(),
  title: nullable(z.string()),
  language: nullish(z.string()),
  family: nullish(z.string()),
  doc_kind: nullish(z.string()),
  law_abbr: nullish(z.string()),
  stand: nullish(z.string()),
  pages: nullable(intMin(0)),
  status: DocumentStatus,
  /** Current ingest stage name while processing. */
  stage: nullish(z.string()),
  error_code: nullish(z.string()),
  searchable: def(z.boolean(), true),
  unsearchable_reason: nullish(z.string()),
  warnings: def(z.record(z.string(), z.unknown()), {}),
  created_at: z.string(),
  /** Library documents only (GET /library, from the corpus manifest). */
  redistributable: nullish(Redistributable),
  licence: nullish(z.string()),
  source_url: nullish(z.string()),
});

export const DocumentList = z.object({ documents: z.array(Document) });
export const AttachRequest = z.object({ document_ids: z.array(Uuid).check(z.minLength(1)) });

/** A highlight box on a rendered page, as fractions of the page size (0..1). */
export const QuoteBox = z.object({
  x: Score,
  y: Score,
  w: Score,
  h: Score,
  /** 1-based PDF page the box is on (a quote across a page break has boxes on each page). */
  page: nullish(PageNo),
});

/** How exact the boxes are: word boxes, line boxes, a block, or the whole page as a fallback. */
export const BoxPrecision = z.enum(['word', 'line', 'block', 'page']);

/** GET /documents/{did}/pages/{n}/meta (P4). */
export const PageMeta = z.object({
  document_id: Uuid,
  page: PageNo,
  printed_page: nullable(z.string()),
  width: z.number().check(z.positive()),
  height: z.number().check(z.positive()),
  boxes: def(z.array(z.extend(QuoteBox, { chunk_id: nullish(ChunkId) })), []),
  box_precision: BoxPrecision,
});

/** GET /chunks/{doc8}:{ordinal} (P4): one chunk as stored, decrypted for display. */
export const Chunk = z.object({
  id: ChunkId,
  document_id: Uuid,
  ordinal: intMin(0),
  level: nullish(z.enum(['leaf', 'parent'])),
  kind: nullish(z.string()),
  anchor: z.string(),
  path: def(z.array(z.string()), []),
  page: PageNo,
  page_end: PageNo,
  printed_page: nullable(z.string()),
  section: nullable(z.string()),
  text: z.string(),
  tokens: nullish(intMin(0)),
  ref_laws: def(z.array(z.string()), []),
  flags: def(z.array(z.string()), []),
});

// ---------- turns (P4) ----------

export const Citation = z.object({
  n: intMin(1),
  document_id: Uuid,
  file: z.string(),
  title: nullable(z.string()),
  anchor: z.string(),
  page: PageNo,
  page_end: PageNo,
  printed_page: nullable(z.string()),
  section: nullable(z.string()),
  quote: z.string(),
  verified: z.boolean(),
  chunk_id: ChunkId,
  boxes: def(z.array(QuoteBox), []),
  box_precision: BoxPrecision,
  score: nullable(Score),
});

const Obj = z.record(z.string(), z.unknown());

export const Turn = z.object({
  id: Uuid,
  session_id: Uuid,
  seq: intMin(1),
  status: TurnStatus,
  /** Stage in progress while running. */
  stage: nullish(z.string()),
  outcome: nullish(z.string()),
  refusal_reason: nullish(RefusalReason),
  question: z.string(),
  /** The query after Q1 (history-aware rewrite). */
  rewrite: nullish(z.string()),
  answer: nullish(z.string()),
  /** Sentences the model wrote that no surviving citation backs ("not from your documents"). */
  unbacked: def(z.array(z.string()), []),
  citations: def(z.array(Citation), []),
  /** Q0–Q10 stage records (the glass box tabs). */
  stages: def(z.array(StageRecord), []),
  /** Exact request body sent to the model (auth masked). */
  request: nullish(Obj),
  reply: nullish(Obj),
  checks: nullish(Obj),
  tokens: nullish(z.record(z.string(), nullable(intMin(0)))),
  memory: nullish(Obj),
  provider: nullish(Provider),
  model: nullish(z.string()),
  fallback: nullish(Obj),
  thinking: def(z.boolean(), false),
  /** Where the question sits in the Paragraph Atlas (centroid of its top-k neighbours). */
  atlas_xy: nullish(z.tuple([z.number(), z.number()])),
  timings_ms: def(z.record(z.string(), intMin(0)), {}),
  error: nullish(z.object({ code: z.string(), message: z.string() })),
  created_at: nullish(z.string()),
});

export const TurnList = z.object({ turns: z.array(Turn) });
export const TurnStart = z.object({
  message: z.string().check(z.trim(), z.minLength(1)),
  document_ids: opt(z.array(Uuid)),
  thinking: opt(z.boolean()),
});
/** POST /sessions/{sid}/turns answers 202 with the new turn's id; poll GET /turns/{tid}. */
export const TurnAccepted = z.object({
  id: Uuid,
  session_id: Uuid,
  seq: intMin(1),
  status: TurnStatus,
});

// ---------- memory (P4) ----------

export const MemoryNote = z.object({
  turn_seq: intMin(1),
  /** The note line exactly as it goes into the prompt. */
  text: z.string(),
  user_message: nullish(z.string()),
  reply_gave: nullish(z.string()),
  sources: def(z.array(z.string()), []),
  created_at: nullish(z.string()),
});

export const Memory = z.object({
  session_id: Uuid,
  provider: nullish(Provider),
  window_tokens: intMin(0),
  room_tokens: nullable(intMin(0)),
  projected_tokens: nullable(intMin(0)),
  /** The compaction line as a fraction of the window (0.7 unless lowered, and a lowered line is labelled). */
  line: Score,
  line_tokens: nullish(intMin(0)),
  line_lowered: def(z.boolean(), false),
  context_budget_tokens: nullish(intMin(0)),
  notes: def(z.array(MemoryNote), []),
  /** Seq numbers of the turns kept in full. */
  full_turns: def(z.array(intMin(1)), []),
  compacting: z.boolean(),
});

// ---------- stateless ask (P4) ----------

export const AskRequest = z.object({
  question: z.string().check(z.trim(), z.minLength(1)),
  document_ids: opt(z.array(Uuid)),
  provider: opt(ProviderChoice),
});

export const AskResponse = z.extend(z.omit(Turn, { id: true, session_id: true, seq: true }), {
  id: nullish(Uuid),
});

// ---------- snapshot files (P6, plan 11.6) ----------

/** Every snapshot file says whether it is a placeholder; a placeholder never carries a number. */
const SnapshotMeta = z.object({
  placeholder: def(z.boolean(), false),
  run_id: nullish(z.string()),
  created_at: nullish(IsoUtc),
  provider: nullish(z.string()),
});

/** A measured value with its 95% interval and n. */
export const MetricValue = z.object({
  value: z.number(),
  ci_low: nullish(z.number()),
  ci_high: nullish(z.number()),
  n: nullish(intMin(0)),
});

export const MetricRow = z.object({
  key: z.string(),
  by_provider: def(z.record(z.string(), nullable(MetricValue)), {}),
});

/** results/latest.json */
export const ResultsLatest = z.extend(SnapshotMeta, {
  lock_sha256: nullish(z.string()),
  runs_per_provider: nullish(intMin(0)),
  metrics: def(z.array(MetricRow), []),
});

/**
 * results/providers.json, results/repro.json, results/dev_arms.json (written by `make export`): flat rows, the
 * column order (canonical JSON sorts row keys) and notes that say in words what is not recorded.
 */
export const ResultsTable = z.extend(SnapshotMeta, {
  columns: def(z.array(z.string()), []),
  rows: def(z.array(Obj), []),
  notes: def(z.array(z.string()), []),
});

/** providers.json (the snapshot's provider panel). */
export const SnapshotProviders = z.extend(SnapshotMeta, { providers: def(z.array(ProviderStatus), []) });

/** library.json */
export const SnapshotLibrary = z.extend(SnapshotMeta, { documents: def(z.array(LibraryDocument), []) });

/** atlas_queries.json: recorded questions placed in the atlas. */
export const AtlasQueries = z.extend(SnapshotMeta, {
  queries: def(z.array(z.object({ id: z.string(), question: z.string(), xy: z.tuple([z.number(), z.number()]), neighbours: def(z.array(ChunkId), []) })), []),
});

/** session_<id>.json: the recorded session replayed in snapshot mode (turns carry recorded timings). */
export const SnapshotSession = z.extend(SnapshotMeta, {
  session: Session,
  documents: def(z.array(Document), []),
  turns: def(z.array(Turn), []),
  /** Memory state after each turn, in turn order. */
  memory: def(z.array(Memory), []),
  /** Where the recorded detail lives, keyed like the live routes: trace by document id, pages by `<did>:<n>`. */
  assets: def(
    z.object({
      traces: def(z.record(z.string(), z.string()), {}),
      pages: def(z.record(z.string(), z.string()), {}),
      page_meta: def(z.record(z.string(), PageMeta), {}),
      chunks: def(z.record(z.string(), Chunk), {}),
    }),
    { traces: {}, pages: {}, page_meta: {}, chunks: {} },
  ),
});

// ---------- inferred types ----------

export type ErrorCode = z.infer<typeof ErrorCode>;
export type ErrorEnvelope = z.infer<typeof ErrorEnvelope>;
export type StageRecord = z.infer<typeof StageRecord>;
export type StageEnvelope = z.infer<typeof StageEnvelope>;
export type ProviderStatus = z.infer<typeof ProviderStatus>;
export type ProvidersResponse = z.infer<typeof ProvidersResponse>;
export type Health = z.infer<typeof Health>;
export type LibraryDocument = z.infer<typeof LibraryDocument>;
export type Redistributable = z.infer<typeof Redistributable>;
export type Library = z.infer<typeof Library>;
export type Session = z.infer<typeof Session>;
export type SessionList = z.infer<typeof SessionList>;
export type SessionCreate = z.infer<typeof SessionCreate>;
export type SessionPatch = z.infer<typeof SessionPatch>;
export type Document = z.infer<typeof Document>;
export type DocumentList = z.infer<typeof DocumentList>;
export type PageMeta = z.infer<typeof PageMeta>;
export type Chunk = z.infer<typeof Chunk>;
export type Citation = z.infer<typeof Citation>;
export type Turn = z.infer<typeof Turn>;
export type TurnList = z.infer<typeof TurnList>;
export type TurnStart = z.infer<typeof TurnStart>;
export type TurnAccepted = z.infer<typeof TurnAccepted>;
export type Memory = z.infer<typeof Memory>;
export type AskRequest = z.infer<typeof AskRequest>;
export type AskResponse = z.infer<typeof AskResponse>;
export type ResultsLatest = z.infer<typeof ResultsLatest>;
export type ResultsTable = z.infer<typeof ResultsTable>;
export type SnapshotProviders = z.infer<typeof SnapshotProviders>;
export type SnapshotLibrary = z.infer<typeof SnapshotLibrary>;
export type AtlasQueries = z.infer<typeof AtlasQueries>;
export type SnapshotSession = z.infer<typeof SnapshotSession>;
