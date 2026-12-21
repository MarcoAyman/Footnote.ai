import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const PUBLIC = resolve(__dirname, '../../public');

export interface FakeFetch {
  fetch: typeof fetch;
  calls: Array<{ url: string; init?: RequestInit }>;
}

/**
 * A fetch that serves /data/* from web/public and answers /api/* with the given JSON bodies (by "METHOD path").
 * Unknown paths answer 404, like a static host.
 */
export function fakeFetch(api: Record<string, { status?: number; body?: unknown }> = {}): FakeFetch {
  const calls: FakeFetch['calls'] = [];
  const f = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    calls.push({ url, init });
    const method = (init?.method ?? 'GET').toUpperCase();
    const hit = api[`${method} ${url}`];
    if (hit) {
      return new Response(hit.body === undefined ? null : JSON.stringify(hit.body), {
        status: hit.status ?? 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    if (url.startsWith('/data/')) {
      const file = resolve(PUBLIC, `.${url}`);
      if (existsSync(file)) return new Response(readFileSync(file), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    return new Response('not found', { status: 404, headers: { 'Content-Type': 'text/plain' } });
  };
  return { fetch: f as typeof fetch, calls };
}
