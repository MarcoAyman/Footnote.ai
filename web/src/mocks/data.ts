/**
 * PLACEHOLDER bodies for MSW (dev `npm run dev:mock` and Vitest). Not a recorded run: every timing is 0, token
 * counts are null, and ranks are only there so the glass-box tables have rows. The quotes are the real text of the
 * synthetic sample lease (data/samples/Mietvertrag_Mueller.pdf, page 2), so the layout can be judged on real German.
 * Shapes follow the API models (src/footnote/api/schemas.py); recorded bodies in src/api/__recorded__/ replace these.
 */
import type { Chunk, Document, Health, Memory, PageMeta, ProviderStatus, Session, StageEnvelope, StageRecord, Turn } from '../api/schemas';

export const PLACEHOLDER_HEADER = 'X-Footnote-Placeholder';
export const T0 = '2026-12-21T00:00:00.000Z';

export const ids = {
  session: '00000000-0000-4000-8000-0000000000a1',
  bgb: '00000000-0000-4000-8000-0000000000d1',
  lease: '00000000-0000-4000-8000-0000000000d2',
  turnAnswered: '00000000-0000-4000-8000-0000000000e1',
  turnRefused: '00000000-0000-4000-8000-0000000000e2',
} as const;

/** Chunk ids `<doc8>:<ordinal5>` of the lease's § 4 paragraphs. */
export const chunks = { abs1: '00000000:00007', abs3: '00000000:00009', para4: '00000000:00006' } as const;

export const QUOTE_ABS1 = 'Der Mieter kann das Mietverhältnis nur mit einer Kündigungsfrist von sechs Monaten zum Ende eines Kalendermonats kündigen';
export const QUOTE_ABS3 = 'Jede Kündigung bedarf der Schriftform.';

export const providers: ProviderStatus[] = [
  { provider: 'ollama', available: false, reason: 'unavailable', chat_model: null, context_tokens: 0, assumed: true, retired: [], probed_at: null, full: false },
  { provider: 'nvidia', available: false, reason: 'no_key', chat_model: null, context_tokens: 0, assumed: true, retired: [], probed_at: null, full: false },
];
/** `GET /providers` answers a map keyed by provider (recorded). */
export const providersBody = { providers: { ollama: providers[0]!, nvidia: providers[1]! } };

export const health: Health = {
  status: 'degraded',
  version: '0.0.0-placeholder',
  git_sha: null,
  db: 'not_built',
  providers: { ollama: providers[0]!, nvidia: providers[1]! },
  embedder: 'unknown',
  bm25_build_ms: null,
};

export const session: Session = {
  id: ids.session,
  title: 'Placeholder session (mock data)',
  provider: 'ollama',
  thinking: false,
  status: 'active',
  created_at: T0,
  updated_at: T0,
  turn_count: 2,
  document_count: 1,
};

const docBase = { language: 'de', family: null, doc_kind: null, law_abbr: null, stand: null, stage: null, error_code: null, searchable: true, unsearchable_reason: null, warnings: {}, created_at: T0 };

export const lease: Document = { ...docBase, id: ids.lease, scope: 'session', name: 'Mietvertrag_Mueller.pdf', title: 'Wohnraummietvertrag', doc_kind: 'contract', pages: 3, status: 'ready' };
export const documents: Document[] = [lease];

/** The library as `GET /library` serves it: the BGB and the sample lease (names only matter for "use the samples"). */
export const library = [
  { ...docBase, id: ids.bgb, scope: 'library', name: 'A01_bgb.pdf', title: 'Bürgerliches Gesetzbuch', family: 'Gesetze', law_abbr: 'BGB', pages: 490, status: 'ready' },
];

const stage = (index: number, name: string, detail: Record<string, unknown> | null, status: StageRecord['status'] = 'ok'): StageRecord => ({
  index,
  name,
  status,
  started_at: T0,
  ms: 0,
  input: {},
  output: {},
  notes: ['placeholder'],
  detail,
});

const hit = (chunk_id: string, ordinal: number, rank: number) => ({ chunk_id, document_id: ids.lease, ordinal, rank, score: 0, matched: [] });
const passage = (label: string, chunk_id: string, text: string, anchor_label: string) => ({
  label,
  chunk_id,
  leaf_ids: [chunk_id],
  document_id: ids.lease,
  level: 'leaf',
  text,
  char_start: 0,
  char_end: text.length,
  page_start: 2,
  page_end: 2,
  printed_page: null,
  anchor_label,
  trail: `Wohnraummietvertrag › § 4 Kündigung › ${anchor_label}`,
  title: 'Wohnraummietvertrag',
  file: 'Mietvertrag_Mueller.pdf',
  tokens: 0,
  fused_rank: Number(label.slice(1)),
  score: null,
  anchor_section: '§ 4',
});

const REQUEST = {
  url: 'http://127.0.0.1:11434/v1/chat/completions',
  headers: { Authorization: 'Bearer ••••••••', 'Content-Type': 'application/json' },
  body: { model: 'placeholder', temperature: 0, seed: 7, messages: [{ role: 'system', content: '…' }, { role: 'user', content: '…' }] },
};
const REPLY = {
  status: 'answered',
  language: 'en',
  sentences: [
    { text: 'The tenant can terminate only with six months’ notice to the end of a calendar month.', cites: [1] },
    { text: 'Every termination must be in writing.', cites: [2] },
  ],
  citations: [
    { n: 1, source: 'S1', quote: QUOTE_ABS1 },
    { n: 2, source: 'S2', quote: QUOTE_ABS3 },
  ],
};
const CHECKS = {
  checks: [
    { n: 1, source: 'S1', chunk_id: chunks.abs1, found: true, verbatim: true, words: 16, whole_leaf: false, page: 2, page_end: 2, box_precision: 'line', boxes: 2, code: null },
    { n: 2, source: 'S2', chunk_id: chunks.abs3, found: true, verbatim: true, words: 5, whole_leaf: false, page: 2, page_end: 2, box_precision: 'line', boxes: 1, code: null },
  ],
  sentences: REPLY.sentences.map((s) => ({ text: s.text, cites: s.cites, backed: true })),
  backed: 2,
  cut: 0,
};

export const turnAnswered: Turn = {
  id: ids.turnAnswered,
  session_id: ids.session,
  seq: 1,
  status: 'answered',
  stage: null,
  outcome: 'answered',
  refusal_reason: null,
  question: 'What notice period applies when the tenant terminates the lease?',
  rewrite: null,
  answer: 'The tenant can terminate only with six months’ notice to the end of a calendar month. [1] Every termination must be in writing. [2]',
  unbacked: [],
  citations: [
    {
      n: 1,
      document_id: ids.lease,
      file: 'Mietvertrag_Mueller.pdf',
      title: 'Wohnraummietvertrag',
      anchor: '§ 4 Abs. 1',
      page: 2,
      page_end: 2,
      printed_page: null,
      section: '§ 4',
      quote: QUOTE_ABS1,
      verified: true,
      chunk_id: chunks.abs1,
      boxes: [
        { x: 0.09, y: 0.1, w: 0.82, h: 0.018, page: 2 },
        { x: 0.09, y: 0.12, w: 0.5, h: 0.018, page: 2 },
      ],
      box_precision: 'line',
      score: null,
    },
    {
      n: 2,
      document_id: ids.lease,
      file: 'Mietvertrag_Mueller.pdf',
      title: 'Wohnraummietvertrag',
      anchor: '§ 4 Abs. 3',
      page: 2,
      page_end: 2,
      printed_page: null,
      section: '§ 4',
      quote: QUOTE_ABS3,
      verified: true,
      chunk_id: chunks.abs3,
      boxes: [{ x: 0.09, y: 0.16, w: 0.45, h: 0.018, page: 2 }],
      box_precision: 'line',
      score: null,
    },
  ],
  stages: [
    stage(0, 'intake', { chars: 64, language: 'en', seq: 1, provider: 'ollama', thinking: false, scope_count: 1 }),
    stage(1, 'rewrite', { ran: false, code: 'first_turn', query: 'What notice period applies when the tenant terminates the lease?', source_turns: [] }, 'skipped'),
    stage(2, 'anchors', { anchors: { laws: [], anchors: [] }, scope: { library_only: false, document_ids: [ids.lease], held_laws: [], cited_laws: ['BGB'] }, law_checks: [], refusal: null }),
    stage(3, 'search', {
      arms: [
        { arm: 'anchor', status: 'skipped', ms: 0, searched: 0, hits: [], code: 'no_anchor' },
        { arm: 'bm25', status: 'ok', ms: 0, searched: 12, hits: [hit(chunks.abs1, 7, 1), hit(chunks.abs3, 9, 2)] },
        { arm: 'dense', status: 'ok', ms: 0, searched: 12, hits: [hit(chunks.abs3, 9, 1), hit(chunks.abs1, 7, 2)] },
      ],
      query_stems: ['notic', 'period', 'tenant', 'termin'],
      embed_ms: 0,
    }),
    stage(4, 'fuse', {
      rrf_k: 60,
      weights: { anchor: 1, bm25: 1, dense: 1 },
      fused: [
        { chunk_id: chunks.abs1, document_id: ids.lease, ordinal: 7, rank: 1, score: 0, ranks: { bm25: 1, dense: 2 }, contributions: {}, cosine: null, also_at: [] },
        { chunk_id: chunks.abs3, document_id: ids.lease, ordinal: 9, rank: 2, score: 0, ranks: { bm25: 2, dense: 1 }, contributions: {}, cosine: null, also_at: [] },
      ],
      grade: { grade: 'ok', signal: null, anchor_hit: false, ok_min: 0, low_min: 0 },
      refusal: null,
      atlas_xy: null,
    }),
    stage(5, 'select', {
      budget_tokens: 0,
      used_tokens: 0,
      passages: [passage('S1', chunks.abs1, `§ 4 Abs. 1: ${QUOTE_ABS1} (Kündigungsfrist des Mieters: sechs Monate).`, '§ 4 Abs. 1'), passage('S2', chunks.abs3, `§ 4 Abs. 3: ${QUOTE_ABS3}`, '§ 4 Abs. 3')],
      skipped: [],
    }),
    stage(6, 'prompt', {
      window: { provider: 'ollama', window: 16384, output_reserve: 0, thinking_reserve: 0, room: 0, context_budget: 0, line_tokens: 0, line_share: 0.7, lowered: false },
      estimate: { system: 0, notes: 0, turns: 0, context: 0, question: 0, total: 0, factor: 1 },
      fits: true,
      rescue: null,
      request: REQUEST,
    }),
    stage(7, 'generate', { provider: 'ollama', model: 'placeholder', fallback: [], reply: REPLY, raw: null, reasoning: null, repaired: false, estimate: 0, prompt_tokens: null, completion_tokens: null, room: 0, calibration: null }),
    stage(8, 'verify', CHECKS),
    stage(9, 'refuse', { outcome: 'answered', decision: { refuse: false, reason: null, stage: 9, codes: [] } }),
    stage(10, 'store', { stored: true, tracker: { projected: 0, line_tokens: 0, window: 16384, compact: false, candidates: [] }, compaction: null }),
  ],
  request: REQUEST,
  reply: REPLY,
  checks: CHECKS,
  tokens: { estimate: null, prompt_tokens: null, completion_tokens: null, room: null, window: 16384 },
  memory: { stored: true, tracker: { projected: 0, line_tokens: 0, window: 16384, compact: false, candidates: [] }, compaction: null },
  provider: 'ollama',
  model: 'placeholder',
  fallback: null,
  thinking: false,
  atlas_xy: null,
  timings_ms: {},
  error: null,
  created_at: T0,
};

export const turnRefused: Turn = {
  ...turnAnswered,
  id: ids.turnRefused,
  seq: 2,
  status: 'refused',
  outcome: 'refused',
  refusal_reason: 'code:law_not_in_scope',
  question: 'Welche Strafe droht nach § 242 StGB für einen Diebstahl?',
  answer: 'Das Strafgesetzbuch ist nicht unter Ihren Dokumenten.',
  citations: [],
  request: null,
  reply: null,
  checks: null,
  stages: [
    stage(0, 'intake', { chars: 56, language: 'de', seq: 2, provider: 'ollama', thinking: false, scope_count: 1 }),
    stage(1, 'rewrite', { ran: false, code: 'rewrite_failed', query: 'Welche Strafe droht nach § 242 StGB für einen Diebstahl?', source_turns: [] }, 'skipped'),
    stage(2, 'anchors', {
      anchors: { laws: [{ abbr: 'StGB', surface: 'StGB', start: 30, end: 34, via: 'abbr', after_trigger: true }], anchors: [{ kind: 'section', law: 'StGB', section: '242', label: '§ 242 StGB', start: 24, end: 34 }] },
      scope: { library_only: false, document_ids: [ids.lease], held_laws: [], cited_laws: ['BGB'] },
      law_checks: [{ abbr: 'StGB', status: 'not_in_scope', held_by: 0, cited_by: 0 }],
      refusal: { refuse: true, reason: 'code:law_not_in_scope', stage: 2, codes: ['law_not_in_scope:STGB'] },
    }, 'failed'),
    stage(3, 'search', null, 'skipped'),
  ],
};

export const memory: Memory = {
  session_id: ids.session,
  provider: 'ollama',
  window_tokens: 16384,
  room_tokens: null,
  projected_tokens: null,
  line: 0.7,
  line_tokens: null,
  line_lowered: false,
  context_budget_tokens: null,
  notes: [],
  full_turns: [1, 2],
  compacting: false,
};

export const pageMeta: PageMeta = { document_id: ids.lease, page: 2, printed_page: null, width: 595, height: 842, boxes: [], box_precision: 'page' };

export const chunk: Chunk = {
  id: chunks.abs1,
  document_id: ids.lease,
  ordinal: 7,
  level: 'leaf',
  kind: 'paragraph',
  anchor: '§ 4 Abs. 1',
  path: ['Wohnraummietvertrag', '§ 4 Kündigung'],
  page: 2,
  page_end: 2,
  printed_page: null,
  section: '§ 4',
  text: `§ 4 Abs. 1: ${QUOTE_ABS1} (Kündigungsfrist des Mieters: sechs Monate).`,
  tokens: null,
  ref_laws: [],
  flags: [],
};

export const trace: StageEnvelope = {
  subject: 'ingest',
  subject_id: ids.lease,
  stages: [stage(0, 'intake', null), stage(1, 'triage', null), stage(2, 'extract', null), stage(3, 'structure', null), stage(4, 'chunk', null), stage(5, 'embed', null)],
};

/** A plain page drawing for the mock page image (the real API renders WebP). */
export const pageSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="595" height="842" viewBox="0 0 595 842"><rect width="595" height="842" fill="#fbfaf6"/>${Array.from(
  { length: 30 },
  (_, i) => `<rect x="54" y="${70 + i * 22}" width="${i % 4 === 3 ? 260 : 487}" height="6" fill="#d9d4c7"/>`,
).join('')}</svg>`;
