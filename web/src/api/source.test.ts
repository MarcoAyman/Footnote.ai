import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';
import * as D from '../mocks/data';
import { server } from '../mocks/node';
import { fakeFetch } from '../test/fakeFetch';
import { createClient } from './client';
import { ApiError } from './errors';
import { createSource } from './source';

describe('source adapter: mode switch', () => {
  it('live mode reads the API, snapshot mode reads /data files', async () => {
    const live = fakeFetch({ 'GET /api/v1/providers': { body: D.providersBody } });
    const snap = fakeFetch();
    const a = createSource({ mode: 'live', fetch: live.fetch });
    const b = createSource({ mode: 'snapshot', fetch: snap.fetch });
    expect([a.mode, a.canAsk, b.mode, b.canAsk]).toEqual(['live', true, 'snapshot', false]);
    expect(await a.providers()).toHaveLength(2);
    expect(await b.providers()).toEqual([]);
    expect(live.calls.map((c) => c.url)).toEqual(['/api/v1/providers']);
    expect(snap.calls.map((c) => c.url)).toEqual(['/data/providers.json']);
  });

  it('results are static files in both modes', async () => {
    for (const mode of ['live', 'snapshot'] as const) {
      const f = fakeFetch();
      const latest = await createSource({ mode, fetch: f.fetch }).resultsLatest();
      expect(latest.placeholder).toBe(false); // the file `make export` writes
      expect(latest.metrics.length).toBeGreaterThan(0);
      expect(f.calls.map((c) => c.url)).toEqual(['/data/results/latest.json']);
    }
  });

  it('snapshot mode is read-only and says what is missing', async () => {
    const s = createSource({ mode: 'snapshot', fetch: fakeFetch().fetch });
    await expect(s.createSession()).rejects.toMatchObject({ code: 'snapshot_read_only' });
    await expect(s.startTurn(D.ids.session, { message: 'x' })).rejects.toMatchObject({ code: 'snapshot_read_only' });
    expect(await s.sessions()).toEqual([]);
    await expect(s.turns(D.ids.session)).rejects.toMatchObject({ code: 'snapshot_missing' });
    await expect(s.atlas()).rejects.toMatchObject({ code: 'snapshot_missing' });
  });

  it('snapshot mode replays a recorded session file', async () => {
    const body = { session: D.session, documents: D.documents, turns: [D.turnAnswered, D.turnRefused], memory: [D.memory], assets: { pages: { [`${D.ids.bgb}:178`]: 'pages/A01_p178.webp' } } };
    const f = fakeFetch({ 'GET /data/session_abc.json': { body } });
    const s = createSource({ mode: 'snapshot', fetch: f.fetch, snapshotSession: 'abc' });
    expect((await s.sessions())[0]?.id).toBe(D.ids.session);
    expect(await s.turns(D.ids.session)).toHaveLength(2);
    expect((await s.turn(D.ids.turnRefused)).status).toBe('refused');
    expect(await s.pageImageUrl(D.ids.bgb, 178)).toBe('/data/pages/A01_p178.webp');
    await expect(s.session('00000000-0000-4000-8000-000000000999')).rejects.toMatchObject({ code: 'not_found' });
    expect(f.calls.filter((c) => c.url === '/data/session_abc.json')).toHaveLength(1); // loaded once
  });

  it('atlasMeta reads the static sidecar in both modes: parsed, null when malformed, snapshot_missing when absent', async () => {
    const meta = { version: 1, count: 2, families: [{ id: 1, name: 'Gesetze' }] };
    const ok = fakeFetch({ 'GET /data/atlas.json': { body: meta } });
    expect(await createSource({ mode: 'live', fetch: ok.fetch }).atlasMeta()).toEqual(meta);
    const bad = fakeFetch({ 'GET /data/atlas.json': { body: { version: 'x' } } });
    expect(await createSource({ mode: 'snapshot', fetch: bad.fetch }).atlasMeta()).toBeNull();
    await expect(createSource({ mode: 'snapshot', fetch: fakeFetch().fetch }).atlasMeta()).rejects.toMatchObject({ code: 'snapshot_missing' });
  });

  it('a static host answering index.html for a missing JSON file counts as missing', async () => {
    const html = (async () => new Response('<!doctype html>', { status: 200, headers: { 'Content-Type': 'text/html' } })) as typeof fetch;
    await expect(createSource({ mode: 'snapshot', fetch: html }).library()).rejects.toMatchObject({ code: 'snapshot_missing' });
  });
});

describe('client against the MSW placeholder handlers', () => {
  beforeAll(() => server.listen({ onUnhandledRequest: 'error' }));
  afterEach(() => server.resetHandlers());
  afterAll(() => server.close());
  // MSW resolves the relative handler paths against the page origin (jsdom).
  const base = new URL('/api/v1', window.location.origin).href;

  it('parses every read route', async () => {
    const api = createClient({ baseUrl: base });
    expect((await api.health()).version).toContain('placeholder');
    expect((await api.sessions()).sessions[0]?.title).toMatch(/Placeholder/);
    expect((await api.turn(D.ids.turnRefused)).refusal_reason).toBe('code:law_not_in_scope');
    expect((await api.memory(D.ids.session)).compacting).toBe(false);
    expect((await api.trace(D.ids.bgb)).subject).toBe('ingest');
    expect((await api.startTurn(D.ids.session, { message: 'Frist?' })).status).toBe('running');
    await expect(api.deleteSession(D.ids.session)).resolves.toBeUndefined();
  });

  it('turns an error envelope into ApiError with code, status and request id', async () => {
    const api = createClient({ baseUrl: base });
    const err = await api.session('00000000-0000-4000-8000-000000000999').catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ code: 'not_found', status: 404, requestId: '0'.repeat(32) });
  });
});

describe('client request rules', () => {
  it('sends X-Footnote-Client on writes only, JSON bodies validated first', async () => {
    const f = fakeFetch({
      'GET /api/v1/sessions': { body: { sessions: [] } },
      'POST /api/v1/sessions': { status: 201, body: D.session },
    });
    const api = createClient({ fetch: f.fetch });
    await api.sessions();
    await api.createSession({ title: 'Mietsache' });
    const [get, post] = f.calls;
    expect((get?.init?.headers as Record<string, string>)['X-Footnote-Client']).toBeUndefined();
    expect((post?.init?.headers as Record<string, string>)['X-Footnote-Client']).toBe('1');
    expect(post?.init?.body).toBe(JSON.stringify({ title: 'Mietsache' }));
    expect(() => api.startTurn(D.ids.session, { message: '' })).toThrow();
  });

  it('a body that breaks the contract is a bad_response, reported by path not value', async () => {
    const f = fakeFetch({ 'GET /api/v1/health': { body: { ...D.health, db: 'secret text' } } });
    const err = await createClient({ fetch: f.fetch })
      .health()
      .catch((e: unknown) => e as ApiError);
    expect(err).toMatchObject({ code: 'bad_response' });
    expect((err as ApiError).message).toContain('db: invalid_value');
    expect((err as ApiError).message).not.toContain('secret text');
  });

  it('a dead API is a network error with a hint', async () => {
    const down = (async () => {
      throw new TypeError('fetch failed');
    }) as typeof fetch;
    await expect(createClient({ fetch: down }).health()).rejects.toMatchObject({ code: 'network' });
  });
});
