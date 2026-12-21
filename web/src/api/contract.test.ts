/**
 * make contract-check: every recorded API body in src/api/__recorded__/ must parse with its zod schema.
 * Each file is `{ "method", "path", "status", "body" }` (see the README there). Error statuses parse as the error
 * envelope; 204 has no body.
 */
import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import type * as z from 'zod/mini';
import * as S from './schemas';

const DIR = resolve(__dirname, '__recorded__');

const UUID = '[0-9a-fA-F-]{36}';
/** Route pattern → schema, per method (plan 11.5). */
const ROUTES: Array<[string, RegExp, z.ZodMiniType | null]> = [
  ['GET', /^\/api\/v1\/health$/, S.Health],
  ['GET', /^\/api\/v1\/providers$/, S.ProvidersResponse],
  ['POST', /^\/api\/v1\/providers\/probe$/, S.ProvidersResponse],
  ['GET', /^\/api\/v1\/library$/, S.Library],
  ['GET', /^\/api\/v1\/sessions$/, S.SessionList],
  ['POST', /^\/api\/v1\/sessions$/, S.Session],
  ['GET', new RegExp(`^/api/v1/sessions/${UUID}$`), S.Session],
  ['PATCH', new RegExp(`^/api/v1/sessions/${UUID}$`), S.Session],
  ['DELETE', new RegExp(`^/api/v1/sessions/${UUID}$`), null],
  ['GET', new RegExp(`^/api/v1/sessions/${UUID}/documents$`), S.DocumentList],
  ['POST', new RegExp(`^/api/v1/sessions/${UUID}/documents$`), S.Document],
  ['POST', new RegExp(`^/api/v1/sessions/${UUID}/documents/attach$`), S.DocumentList],
  ['DELETE', new RegExp(`^/api/v1/sessions/${UUID}/documents/${UUID}$`), null],
  ['GET', new RegExp(`^/api/v1/documents/${UUID}$`), S.Document],
  ['GET', new RegExp(`^/api/v1/documents/${UUID}/trace$`), S.StageEnvelope],
  ['GET', new RegExp(`^/api/v1/documents/${UUID}/pages/\\d+/meta$`), S.PageMeta],
  ['GET', /^\/api\/v1\/chunks\/[0-9a-f]{8}:\d{5}$/, S.Chunk],
  ['POST', new RegExp(`^/api/v1/sessions/${UUID}/turns$`), S.TurnAccepted],
  ['GET', new RegExp(`^/api/v1/sessions/${UUID}/turns$`), S.TurnList],
  ['GET', new RegExp(`^/api/v1/turns/${UUID}$`), S.Turn],
  ['GET', new RegExp(`^/api/v1/sessions/${UUID}/memory$`), S.Memory],
  ['POST', /^\/api\/v1\/ask$/, S.AskResponse],
];

interface Recorded {
  method: string;
  path: string;
  status: number;
  body?: unknown;
}

function schemaFor(method: string, path: string, status: number): z.ZodMiniType | null | undefined {
  if (status >= 400) return S.ErrorEnvelope;
  const route = ROUTES.find(([m, re]) => m === method.toUpperCase() && re.test(path.split('?')[0] ?? ''));
  return route ? route[2] : undefined;
}

const files = readdirSync(DIR).filter((f) => f.endsWith('.json'));

describe('contract: recorded API bodies', () => {
  it('the recordings folder is readable', () => {
    expect(Array.isArray(files)).toBe(true);
  });

  it.each(files.length ? files : ['(none recorded yet)'])('%s parses with its schema', (file) => {
    if (!files.length) return;
    const rec = JSON.parse(readFileSync(resolve(DIR, file), 'utf8')) as Recorded;
    const schema = schemaFor(rec.method, rec.path, rec.status);
    expect(schema, `no route for ${rec.method} ${rec.path}`).not.toBeUndefined();
    if (schema === null) {
      expect(rec.status).toBe(204);
      return;
    }
    const parsed = schema!.safeParse(rec.body);
    expect(parsed.success ? 'ok' : parsed.error.issues.map((i) => `${i.path.join('.')}: ${i.code}`).join('; ')).toBe('ok');
  });
});
