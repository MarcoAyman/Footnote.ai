import { describe, expect, it } from 'vitest';
import * as D from '../mocks/data';
import * as S from './schemas';

const rid = 'a'.repeat(32);

describe('schemas: fixed shapes (P1)', () => {
  it('error envelope parses every contract code and rejects an unknown one', () => {
    for (const code of S.ErrorCode.options) {
      expect(S.ErrorEnvelope.safeParse({ error: { code, message: 'x', request_id: rid } }).success).toBe(true);
    }
    const withDetails = { error: { code: 'validation_error', message: 'x', request_id: rid, details: [{ loc: ['body', 'message'], type: 'missing' }] } };
    expect(S.ErrorEnvelope.parse(withDetails).error.details?.[0]?.loc).toEqual(['body', 'message']);
    expect(S.ErrorEnvelope.safeParse({ error: { code: 'teapot', message: 'x', request_id: rid } }).success).toBe(false);
    expect(S.ErrorEnvelope.safeParse({ code: 'not_found' }).success).toBe(false);
  });

  it('stage envelope fills defaults, ignores unknown fields, rejects bad records', () => {
    const env = S.StageEnvelope.parse({
      subject: 'turn',
      subject_id: 't1',
      stages: [{ index: 0, name: 'intake', status: 'ok', started_at: '2026-12-21T10:00:00.123Z', ms: 4, extra: 1 }],
    });
    expect(env.stages[0]).toMatchObject({ input: {}, output: {}, notes: [] });
    expect('extra' in env.stages[0]!).toBe(false);
    const bad = (patch: object) =>
      S.StageEnvelope.safeParse({ subject: 'turn', subject_id: 't', stages: [{ index: 0, name: 'x', status: 'ok', started_at: '2026-12-21T10:00:00.000Z', ms: 0, ...patch }] }).success;
    expect(bad({ status: 'done' })).toBe(false);
    expect(bad({ ms: -1 })).toBe(false);
    expect(bad({ started_at: '2026-12-21 10:00' })).toBe(false);
    expect(bad({ started_at: '2026-12-21T10:00:00+01:00' })).toBe(false);
    expect(S.StageEnvelope.safeParse({ subject: 'eval', subject_id: 'x', stages: [] }).success).toBe(false);
  });

  it('health matches api/schemas.py HealthResponse', () => {
    expect(S.Health.parse(D.health).status).toBe('degraded');
    expect(S.Health.safeParse({ ...D.health, db: 'maybe' }).success).toBe(false);
  });

  it('provider status fills its defaults and rejects an unknown reason', () => {
    const p = S.ProviderStatus.parse({ provider: 'nvidia', available: false, reason: 'no_key', chat_model: null, context_tokens: 0, assumed: true });
    expect(p).toMatchObject({ retired: [], probed_at: null, full: false });
    expect(S.ProviderStatus.safeParse({ ...p, reason: 'sleepy' }).success).toBe(false);
    expect(S.ProviderStatus.safeParse({ ...p, provider: 'auto' }).success).toBe(false);
  });
});

describe('schemas: P4 shapes (provisional until recorded)', () => {
  it('parse the placeholder bodies', () => {
    expect(S.Session.parse(D.session).id).toBe(D.ids.session);
    expect(S.DocumentList.parse({ documents: D.documents }).documents).toHaveLength(1);
    expect(S.Turn.parse(D.turnAnswered).citations[0]?.verified).toBe(true);
    expect(S.Turn.parse(D.turnRefused).refusal_reason).toBe('code:law_not_in_scope');
    expect(S.Memory.parse(D.memory).line).toBe(0.7);
  });

  it('reject what the contract forbids', () => {
    const c = D.turnAnswered.citations[0]!;
    expect(S.Citation.safeParse({ ...c, page: 0 }).success).toBe(false); // pages are 1-based
    expect(S.Citation.safeParse({ ...c, score: 1.2 }).success).toBe(false); // scores are 0..1
    expect(S.Citation.safeParse({ ...c, chunk_id: '3fa85f64:12' }).success).toBe(false); // <doc8>:<ordinal5>
    expect(S.Session.safeParse({ ...D.session, id: 'not-a-uuid' }).success).toBe(false);
    expect(S.Turn.safeParse({ ...D.turnAnswered, status: 'thinking' }).success).toBe(false);
    expect(S.Turn.safeParse({ ...D.turnAnswered, refusal_reason: 'shrug' }).success).toBe(false);
  });

  it('validate request bodies before they leave', () => {
    expect(S.TurnStart.safeParse({ message: '   ' }).success).toBe(false);
    expect(S.TurnStart.parse({ message: 'Frist?', thinking: true }).thinking).toBe(true);
    expect(S.AttachRequest.safeParse({ document_ids: [] }).success).toBe(false);
    expect(S.AskRequest.safeParse({ question: 'x', provider: 'local' }).success).toBe(false);
  });

  it('chunk ids follow <doc8>:<ordinal5>', () => {
    expect(S.ChunkId.safeParse('3fa85f64:00012').success).toBe(true);
    expect(S.ChunkId.safeParse('3FA85F64:00012').success).toBe(false);
  });
});

describe('schemas: snapshot files (P6)', () => {
  it('placeholders parse and carry no numbers', () => {
    const latest = S.ResultsLatest.parse({ placeholder: true, metrics: [] });
    expect(latest).toMatchObject({ placeholder: true, metrics: [] });
    expect(S.SnapshotLibrary.parse({ placeholder: true }).documents).toEqual([]);
  });

  it('a recorded session fills its asset maps', () => {
    const s = S.SnapshotSession.parse({ session: D.session, turns: [D.turnAnswered] });
    expect(s.assets).toEqual({ traces: {}, pages: {}, page_meta: {}, chunks: {} });
  });
});
