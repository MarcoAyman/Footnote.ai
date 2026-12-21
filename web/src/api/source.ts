/**
 * The source adapter: one read interface for the views, two backends.
 *
 * - `live`: the local API through the typed client (asking, uploads, deletes all work).
 * - `snapshot`: static files under `/data/` written by `make export` (plan 11.6). Read-only: every write rejects with
 *   `snapshot_read_only`, and the UI turns asking off. A missing file rejects with `snapshot_missing`, so a view can
 *   say "not exported yet" instead of breaking.
 *
 * Results (`/data/results/*.json`), the atlas query file and the atlas sidecar are static in both modes: no API route
 * serves eval results or atlas.json.
 */
import type * as z from 'zod/mini';
import { parseAtlasMeta, type AtlasMeta } from './atlas-decode';
import { createClient, issueSummary, type ApiClient, type DocScope } from './client';
import { ApiError } from './errors';
import * as S from './schemas';

export type DataMode = 'live' | 'snapshot';
export type ResultsTableName = 'providers' | 'repro' | 'dev_arms';

export interface SourceOptions {
  mode: DataMode;
  fetch?: typeof fetch;
  /** Base URL of the snapshot files. Default `/data/`. */
  dataBase?: string;
  /** API base. Default `/api/v1`. */
  apiBase?: string;
  /** Snapshot mode: id of the recorded session file `session_<id>.json` (unset = no recorded session). */
  snapshotSession?: string | null;
}

export interface Source {
  readonly mode: DataMode;
  readonly canAsk: boolean;
  providers(signal?: AbortSignal): Promise<S.ProviderStatus[]>;
  library(signal?: AbortSignal): Promise<S.LibraryDocument[]>;
  atlas(signal?: AbortSignal): Promise<ArrayBuffer>;
  resultsLatest(signal?: AbortSignal): Promise<S.ResultsLatest>;
  resultsTable(name: ResultsTableName, signal?: AbortSignal): Promise<S.ResultsTable>;
  atlasQueries(signal?: AbortSignal): Promise<S.AtlasQueries>;
  /** The atlas sidecar `atlas.json` (family names, UMAP parameters); null when malformed, `snapshot_missing` when absent. */
  atlasMeta(signal?: AbortSignal): Promise<AtlasMeta | null>;

  sessions(signal?: AbortSignal): Promise<S.Session[]>;
  session(sid: string, signal?: AbortSignal): Promise<S.Session>;
  documents(sid: string, signal?: AbortSignal): Promise<S.Document[]>;
  turns(sid: string, signal?: AbortSignal): Promise<S.Turn[]>;
  turn(tid: string, signal?: AbortSignal): Promise<S.Turn>;
  memory(sid: string, signal?: AbortSignal): Promise<S.Memory>;
  /** `scope` (live): a session upload is only visible with its session id; page meta carries quote boxes for turn + cite. */
  trace(did: string, signal?: AbortSignal, scope?: DocScope): Promise<S.StageEnvelope>;
  pageMeta(did: string, n: number, signal?: AbortSignal, scope?: DocScope): Promise<S.PageMeta>;
  /** URL for an <img> of a rendered page; null when the snapshot has no image for it. */
  pageImageUrl(did: string, n: number, signal?: AbortSignal, scope?: DocScope): Promise<string | null>;
  chunk(id: string, signal?: AbortSignal, scope?: DocScope): Promise<S.Chunk>;

  createSession(body?: S.SessionCreate): Promise<S.Session>;
  patchSession(sid: string, body: S.SessionPatch): Promise<S.Session>;
  deleteSession(sid: string): Promise<void>;
  attach(sid: string, documentIds: string[]): Promise<S.Document[]>;
  upload(sid: string, file: File): Promise<S.Document>;
  detach(sid: string, did: string): Promise<void>;
  startTurn(sid: string, body: S.TurnStart): Promise<S.TurnAccepted>;
  probe(full?: boolean): Promise<S.ProviderStatus[]>;
}

/** Reads one static JSON file and parses it. Shared by both modes for results and atlas files. */
function staticReader(doFetch: typeof fetch, dataBase: string) {
  async function raw(file: string, signal?: AbortSignal): Promise<Response> {
    let res: Response;
    try {
      res = await doFetch(`${dataBase}${file}`, { signal });
    } catch (e) {
      if (signal?.aborted) throw new ApiError('aborted', 'The request was cancelled.');
      throw new ApiError('network', `Could not read ${file}.`, 0, null, String(e));
    }
    const type = res.headers.get('Content-Type') ?? '';
    // Static hosts answer an unknown path with the SPA's index.html (200, text/html): that is "missing" too.
    if (res.status === 404 || (file.endsWith('.json') && type.includes('text/html'))) {
      throw new ApiError('snapshot_missing', `${file} is not in this snapshot yet.`, 404);
    }
    if (!res.ok) throw new ApiError('network', `Could not read ${file} (HTTP ${res.status}).`, res.status);
    return res;
  }
  async function json<T extends z.ZodMiniType>(schema: T, file: string, signal?: AbortSignal): Promise<z.infer<T>> {
    const res = await raw(file, signal);
    const parsed = schema.safeParse(await res.json().catch(() => undefined));
    if (!parsed.success) throw new ApiError('bad_response', `${file} does not match its schema: ${issueSummary(parsed.error)}`, res.status);
    return parsed.data;
  }
  return { raw, json };
}

const readOnly = () => Promise.reject(new ApiError('snapshot_read_only', 'This is a recorded snapshot: asking and editing are off.'));

export function createSource(opts: SourceOptions): Source {
  const doFetch = opts.fetch ?? ((...a: Parameters<typeof fetch>) => fetch(...a));
  const dataBase = opts.dataBase ?? '/data/';
  const files = staticReader(doFetch, dataBase);
  const shared = {
    resultsLatest: (signal?: AbortSignal) => files.json(S.ResultsLatest, 'results/latest.json', signal),
    resultsTable: (name: ResultsTableName, signal?: AbortSignal) => files.json(S.ResultsTable, `results/${name}.json`, signal),
    atlasQueries: (signal?: AbortSignal) => files.json(S.AtlasQueries, 'atlas_queries.json', signal),
    atlasMeta: async (signal?: AbortSignal) => parseAtlasMeta(await (await files.raw('atlas.json', signal)).json().catch(() => null)),
  };
  return opts.mode === 'live' ? liveSource(createClient({ baseUrl: opts.apiBase, fetch: doFetch }), shared) : snapshotSource(files, shared, opts.snapshotSession ?? null, dataBase);
}

type Shared = Pick<Source, 'resultsLatest' | 'resultsTable' | 'atlasQueries' | 'atlasMeta'>;

function liveSource(api: ApiClient, shared: Shared): Source {
  return {
    mode: 'live',
    canAsk: true,
    ...shared,
    providers: async (signal) => Object.values((await api.providers(signal)).providers),
    library: async (signal) => (await api.library(signal)).documents,
    atlas: (signal) => api.atlas(signal),
    sessions: async (signal) => (await api.sessions(signal)).sessions,
    session: (sid, signal) => api.session(sid, signal),
    documents: async (sid, signal) => (await api.documents(sid, signal)).documents,
    turns: async (sid, signal) => (await api.turns(sid, signal)).turns,
    turn: (tid, signal) => api.turn(tid, signal),
    memory: (sid, signal) => api.memory(sid, signal),
    trace: (did, signal, scope) => api.trace(did, signal, scope),
    pageMeta: (did, n, signal, scope) => api.pageMeta(did, n, signal, scope),
    pageImageUrl: async (did, n, _signal, scope) => api.pageImageUrl(did, n, scope),
    chunk: (id, signal, scope) => api.chunk(id, signal, scope),
    createSession: (body) => api.createSession(body),
    patchSession: (sid, body) => api.patchSession(sid, body),
    deleteSession: (sid) => api.deleteSession(sid),
    attach: async (sid, ids) => (await api.attach(sid, ids)).documents,
    upload: (sid, file) => api.upload(sid, file),
    detach: (sid, did) => api.detach(sid, did),
    startTurn: (sid, body) => api.startTurn(sid, body),
    probe: async (full) => Object.values((await api.probe({ full })).providers),
  };
}

function snapshotSource(files: ReturnType<typeof staticReader>, shared: Shared, sessionId: string | null, dataBase: string): Source {
  let recorded: Promise<S.SnapshotSession> | null = null;
  const missing = (what: string) => Promise.reject(new ApiError('snapshot_missing', `${what} is not in this snapshot.`, 404));
  const load = (signal?: AbortSignal) => {
    if (!sessionId) return Promise.reject(new ApiError('snapshot_missing', 'This snapshot has no recorded session yet.', 404));
    recorded ??= files.json(S.SnapshotSession, `session_${sessionId}.json`, signal).catch((e: unknown) => {
      recorded = null;
      throw e;
    });
    return recorded;
  };
  const ownSession = async (sid: string, signal?: AbortSignal) => {
    const s = await load(signal);
    if (s.session.id !== sid) throw new ApiError('not_found', 'No such session in this snapshot.', 404);
    return s;
  };
  return {
    mode: 'snapshot',
    canAsk: false,
    ...shared,
    providers: async (signal) => (await files.json(S.SnapshotProviders, 'providers.json', signal)).providers,
    library: async (signal) => (await files.json(S.SnapshotLibrary, 'library.json', signal)).documents,
    atlas: async (signal) => (await files.raw('atlas.bin', signal)).arrayBuffer(),
    sessions: async (signal) => (sessionId ? [(await load(signal)).session] : []),
    session: async (sid, signal) => (await ownSession(sid, signal)).session,
    documents: async (sid, signal) => (await ownSession(sid, signal)).documents,
    turns: async (sid, signal) => (await ownSession(sid, signal)).turns,
    turn: async (tid, signal) => {
      const t = (await load(signal)).turns.find((x) => x.id === tid);
      return t ?? missing('That turn');
    },
    memory: async (sid, signal) => {
      const m = (await ownSession(sid, signal)).memory.at(-1);
      return m ?? missing('Memory state');
    },
    trace: async (did, signal) => {
      const file = (await load(signal)).assets.traces[did];
      return file ? files.json(S.StageEnvelope, file, signal) : missing('That trace');
    },
    pageMeta: async (did, n, signal) => (await load(signal)).assets.page_meta[`${did}:${n}`] ?? missing('That page'),
    pageImageUrl: async (did, n, signal) => {
      const file = (await load(signal)).assets.pages[`${did}:${n}`];
      return file ? `${dataBase}${file}` : null;
    },
    chunk: async (id, signal) => (await load(signal)).assets.chunks[id] ?? missing('That chunk'),
    createSession: readOnly,
    patchSession: readOnly,
    deleteSession: readOnly,
    attach: readOnly,
    upload: readOnly,
    detach: readOnly,
    startTurn: readOnly,
    probe: readOnly,
  };
}
