/**
 * PLACEHOLDER bodies for MSW (dev `npm run dev:mock` and Vitest). Not a recorded run: timings are 0, token counts
 * null, and no measured number appears anywhere. The quotes are the real text of BGB page 178 so the layout can be
 * judged on real German. P4 records real bodies into src/api/__recorded__/; the workspace builder moves to those.
 */
import type { Document, Health, Memory, ProviderStatus, Session, StageRecord, Turn } from '../api/schemas';

export const PLACEHOLDER_HEADER = 'X-Footnote-Placeholder';
export const T0 = '2026-12-21T00:00:00.000Z';

export const ids = {
  session: '00000000-0000-4000-8000-0000000000a1',
  bgb: '00000000-0000-4000-8000-0000000000d1',
  lease: '00000000-0000-4000-8000-0000000000d2',
  turnAnswered: '00000000-0000-4000-8000-0000000000e1',
  turnRefused: '00000000-0000-4000-8000-0000000000e2',
} as const;

export const providers: ProviderStatus[] = [
  { provider: 'ollama', available: false, reason: 'unavailable', chat_model: null, context_tokens: 0, assumed: true, retired: [], probed_at: null, full: false },
  { provider: 'nvidia', available: false, reason: 'no_key', chat_model: null, context_tokens: 0, assumed: true, retired: [], probed_at: null, full: false },
];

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

export const documents: Document[] = [
  {
    id: ids.bgb,
    session_id: null,
    scope: 'library',
    file: 'A01_bgb.pdf',
    title: 'Bürgerliches Gesetzbuch',
    pages: 490,
    status: 'ready',
    stage: null,
    progress: null,
    error: null,
    created_at: T0,
  },
];

const stage = (index: number, name: string, status: StageRecord['status'] = 'ok'): StageRecord => ({
  index,
  name,
  status,
  started_at: T0,
  ms: 0,
  input: {},
  output: {},
  notes: ['placeholder'],
  detail: null,
});

export const turnAnswered: Turn = {
  id: ids.turnAnswered,
  session_id: ids.session,
  seq: 1,
  status: 'answered',
  outcome: 'answered',
  refusal_reason: null,
  question: 'By when must notice be given for an ordinary termination of a residential tenancy?',
  answer: 'Notice must be given no later than the third working day of a calendar month, and takes effect at the end of the month after next. [1]',
  citations: [
    {
      n: 1,
      document_id: ids.bgb,
      file: 'A01_bgb.pdf',
      title: 'Bürgerliches Gesetzbuch',
      anchor: '§ 573c Abs. 1 S. 1 BGB',
      page: 178,
      page_end: 178,
      printed_page: null,
      section: '§ 573c',
      quote: 'Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig.',
      verified: true,
      chunk_id: '00000000:00001',
      boxes: [],
      box_precision: 'page',
      score: null,
    },
  ],
  stages: [stage(0, 'intake'), stage(2, 'anchors'), stage(3, 'search'), stage(4, 'fuse'), stage(5, 'select')],
  request: null,
  reply: null,
  checks: null,
  tokens: { prompt: null, completion: null },
  memory: null,
  provider: 'ollama',
  model: null,
  fallback: null,
  atlas_xy: null,
  timings_ms: {},
  error: null,
};

export const turnRefused: Turn = {
  ...turnAnswered,
  id: ids.turnRefused,
  seq: 2,
  status: 'refused',
  outcome: 'refused',
  refusal_reason: 'code:law_not_in_scope',
  question: 'Welche Strafe droht nach § 242 StGB für einen Diebstahl?',
  answer: null,
  citations: [],
  stages: [stage(0, 'intake'), stage(2, 'anchors', 'failed'), stage(3, 'search', 'skipped')],
};

export const memory: Memory = {
  session_id: ids.session,
  window_tokens: 16384,
  room_tokens: null,
  projected_tokens: null,
  line: 0.7,
  line_lowered: false,
  notes: [],
  full_turns: [1, 2],
  compacting: false,
};
