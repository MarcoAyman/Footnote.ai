/**
 * Typed client for the local API v1. Every response is parsed with its zod schema; an error answer is parsed as the
 * contract's error envelope and thrown as ApiError. Non-GET requests carry `X-Footnote-Client: 1` (CSRF rule).
 */
import type * as z from 'zod/mini';
import { ApiError } from './errors';
import * as S from './schemas';

export const API_BASE = '/api/v1';

export interface ClientOptions {
  /** Default `/api/v1` (Vite proxies `/api` to 127.0.0.1:8040 in dev). */
  baseUrl?: string;
  fetch?: typeof fetch;
}

type Body = unknown;

/** Summarise zod issues by path and code only, never by value (values may hold document text). */
export function issueSummary(error: { issues: ReadonlyArray<{ path: ReadonlyArray<PropertyKey>; code: string }> }): string {
  return error.issues
    .slice(0, 5)
    .map((i) => `${i.path.map(String).join('.') || '(root)'}: ${i.code}`)
    .join('; ');
}

/**
 * Who may read a document's pages, trace and chunks: a session upload is visible only with `?session_id=` of its
 * session; `turnId` + `cite` ask page meta for that citation's quote boxes.
 */
export interface DocScope {
  sessionId?: string | null;
  turnId?: string | null;
  cite?: number | null;
}

function qs(scope?: DocScope): string {
  if (!scope) return '';
  const p = new URLSearchParams();
  if (scope.sessionId) p.set('session_id', scope.sessionId);
  if (scope.turnId) p.set('turn', scope.turnId);
  if (scope.cite != null) p.set('cite', String(scope.cite));
  const q = p.toString();
  return q ? `?${q}` : '';
}

export function createClient(opts: ClientOptions = {}) {
  const base = opts.baseUrl ?? API_BASE;
  const doFetch = opts.fetch ?? ((...a: Parameters<typeof fetch>) => fetch(...a));

  async function send(method: string, path: string, body?: Body, signal?: AbortSignal): Promise<Response> {
    const headers: Record<string, string> = { Accept: 'application/json' };
    let payload: BodyInit | undefined;
    if (method !== 'GET' && method !== 'HEAD') headers['X-Footnote-Client'] = '1';
    if (body instanceof FormData) payload = body;
    else if (body !== undefined) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    }
    let res: Response;
    try {
      res = await doFetch(`${base}${path}`, { method, headers, body: payload, signal, credentials: 'same-origin' });
    } catch (e) {
      if (signal?.aborted) throw new ApiError('aborted', 'The request was cancelled.');
      throw new ApiError('network', 'The local API did not answer. Is `make dev` running?', 0, null, String(e));
    }
    if (!res.ok) throw await toError(res);
    return res;
  }

  async function toError(res: Response): Promise<ApiError> {
    const raw: unknown = await res.json().catch(() => null);
    const parsed = S.ErrorEnvelope.safeParse(raw);
    if (parsed.success) {
      const e = parsed.data.error;
      return new ApiError(e.code, e.message, res.status, e.request_id, e.details);
    }
    return new ApiError('bad_response', `HTTP ${res.status} without a valid error envelope.`, res.status, res.headers.get('X-Request-Id'));
  }

  async function json<T extends z.ZodMiniType>(schema: T, method: string, path: string, body?: Body, signal?: AbortSignal): Promise<z.infer<T>> {
    const res = await send(method, path, body, signal);
    const raw: unknown = await res.json().catch(() => undefined);
    const parsed = schema.safeParse(raw);
    if (!parsed.success) {
      throw new ApiError('bad_response', `Response of ${method} ${path} does not match the contract: ${issueSummary(parsed.error)}`, res.status, res.headers.get('X-Request-Id'));
    }
    return parsed.data;
  }

  const enc = encodeURIComponent;

  return {
    base,
    health: (signal?: AbortSignal) => json(S.Health, 'GET', '/health', undefined, signal),
    providers: (signal?: AbortSignal) => json(S.ProvidersResponse, 'GET', '/providers', undefined, signal),
    probe: (body: z.input<typeof S.ProbeRequest> = {}) => json(S.ProvidersResponse, 'POST', '/providers/probe', S.ProbeRequest.parse(body)),
    library: (signal?: AbortSignal) => json(S.Library, 'GET', '/library', undefined, signal),
    atlas: async (signal?: AbortSignal) => (await send('GET', '/library/atlas', undefined, signal)).arrayBuffer(),

    sessions: (signal?: AbortSignal) => json(S.SessionList, 'GET', '/sessions', undefined, signal),
    createSession: (body: S.SessionCreate = {}) => json(S.Session, 'POST', '/sessions', S.SessionCreate.parse(body)),
    session: (sid: string, signal?: AbortSignal) => json(S.Session, 'GET', `/sessions/${enc(sid)}`, undefined, signal),
    patchSession: (sid: string, body: S.SessionPatch) => json(S.Session, 'PATCH', `/sessions/${enc(sid)}`, S.SessionPatch.parse(body)),
    deleteSession: async (sid: string) => {
      await send('DELETE', `/sessions/${enc(sid)}`);
    },

    documents: (sid: string, signal?: AbortSignal) => json(S.DocumentList, 'GET', `/sessions/${enc(sid)}/documents`, undefined, signal),
    upload: (sid: string, file: File) => {
      const form = new FormData();
      form.append('file', file);
      return json(S.Document, 'POST', `/sessions/${enc(sid)}/documents`, form);
    },
    attach: (sid: string, documentIds: string[]) =>
      json(S.DocumentList, 'POST', `/sessions/${enc(sid)}/documents/attach`, S.AttachRequest.parse({ document_ids: documentIds })),
    detach: async (sid: string, did: string) => {
      await send('DELETE', `/sessions/${enc(sid)}/documents/${enc(did)}`);
    },
    document: (did: string, signal?: AbortSignal, scope?: DocScope) => json(S.Document, 'GET', `/documents/${enc(did)}${qs(scope)}`, undefined, signal),
    trace: (did: string, signal?: AbortSignal, scope?: DocScope) => json(S.StageEnvelope, 'GET', `/documents/${enc(did)}/trace${qs(scope)}`, undefined, signal),
    pageImageUrl: (did: string, n: number, scope?: DocScope) => `${base}/documents/${enc(did)}/pages/${n}.webp${qs(scope)}`,
    pageMeta: (did: string, n: number, signal?: AbortSignal, scope?: DocScope) =>
      json(S.PageMeta, 'GET', `/documents/${enc(did)}/pages/${n}/meta${qs(scope)}`, undefined, signal),
    chunk: (id: string, signal?: AbortSignal, scope?: DocScope) => json(S.Chunk, 'GET', `/chunks/${S.ChunkId.parse(id)}${qs(scope)}`, undefined, signal),

    startTurn: (sid: string, body: S.TurnStart) => json(S.TurnAccepted, 'POST', `/sessions/${enc(sid)}/turns`, S.TurnStart.parse(body)),
    turn: (tid: string, signal?: AbortSignal) => json(S.Turn, 'GET', `/turns/${enc(tid)}`, undefined, signal),
    turns: (sid: string, signal?: AbortSignal) => json(S.TurnList, 'GET', `/sessions/${enc(sid)}/turns`, undefined, signal),
    memory: (sid: string, signal?: AbortSignal) => json(S.Memory, 'GET', `/sessions/${enc(sid)}/memory`, undefined, signal),
    ask: (body: S.AskRequest) => json(S.AskResponse, 'POST', '/ask', S.AskRequest.parse(body)),
  };
}

export type ApiClient = ReturnType<typeof createClient>;
