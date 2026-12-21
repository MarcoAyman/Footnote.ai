import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { isApiError, ApiError } from '../../api/errors';
import { isFinalDocument, isFinalTurn, poll } from '../../api/poll';
import { Turn as TurnSchema, type Document, type Memory, type Turn } from '../../api/schemas';
import type { Source } from '../../api/source';
import type { Resource } from '../../api/useResource';

/**
 * Like useResource, but a reload within the same `group` keeps the last good data visible while it refetches (no
 * skeleton flash after every write). A different group (another session) starts from loading.
 */
export function useGroupResource<T>(group: string | null, nonce: number, load: (signal: AbortSignal) => Promise<T>): Resource<T> {
  const loader = useRef(load);
  useLayoutEffect(() => {
    loader.current = load;
  });
  const [own, setOwn] = useState(0);
  const reload = useCallback(() => setOwn((n) => n + 1), []);
  const [st, setSt] = useState<{ group: string; data?: T; error?: ApiError } | null>(null);
  useEffect(() => {
    if (group === null) return;
    const ctl = new AbortController();
    loader.current(ctl.signal).then(
      (data) => !ctl.signal.aborted && setSt({ group, data }),
      (e: unknown) => !ctl.signal.aborted && setSt({ group, error: asError(e) }),
    );
    return () => ctl.abort();
  }, [group, nonce, own]);
  if (!st || st.group !== group) return { status: 'loading', reload };
  if (st.error) return { status: 'error', error: st.error, reload };
  return { status: 'ready', data: st.data as T, reload };
}

const asError = (e: unknown) => (isApiError(e) ? e : new ApiError('bad_response', String(e)));

/**
 * The workspace's data for one session: documents (polled while any is still being read), turns (the running one
 * polled until final), memory, and the writes that change them. All reads go through the Source, so snapshot mode
 * replays the recorded session and every write there rejects with `snapshot_read_only`.
 */
export function useWorkspaceData(source: Source, sid: string | null, onTurnSettled: () => void) {
  const [docsNonce, setDocsNonce] = useState(0);
  const [turnsNonce, setTurnsNonce] = useState(0);
  const docsKey = sid ? `docs:${sid}:${docsNonce}` : null;
  const docs = useGroupResource(sid, docsNonce, (s) => source.documents(sid ?? '', s));
  const turns = useGroupResource(sid, turnsNonce, (s) => source.turns(sid ?? '', s));
  const memory = useGroupResource<Memory>(sid, turnsNonce, (s) => source.memory(sid ?? '', s));
  const [liveDocs, setLiveDocs] = useState<{ key: string; list: Document[] } | null>(null);
  const [running, setRunning] = useState<Turn | null>(null);
  const [failure, setFailure] = useState<{ sid: string | null; error: ApiError } | null>(null);
  const error = failure && failure.sid === sid ? failure.error : null;
  const setError = useCallback((e: ApiError | null) => setFailure(e ? { sid, error: e } : null), [sid]);
  const settled = useRef(onTurnSettled);
  useEffect(() => {
    settled.current = onTurnSettled;
  });

  const documents: Document[] = (liveDocs && liveDocs.key === docsKey ? liveDocs.list : docs.data) ?? [];
  const pendingDocs = documents.some((d) => !isFinalDocument(d));

  // Poll the document list while any document is queued or being read; each answer updates the shelf.
  useEffect(() => {
    if (!sid || !docsKey || !pendingDocs || !source.canAsk) return;
    const ctl = new AbortController();
    poll(
      async (signal) => {
        const list = await source.documents(sid, signal);
        setLiveDocs({ key: docsKey, list });
        return list;
      },
      (list) => list.every(isFinalDocument),
      { signal: ctl.signal },
    ).catch((e: unknown) => {
      if (!ctl.signal.aborted) setError(asError(e));
    });
    return () => ctl.abort();
  }, [sid, docsKey, pendingDocs, source, setError]);

  const listed = turns.data ?? [];
  const list = running && running.session_id === sid ? (listed.some((t) => t.id === running.id) ? listed.map((t) => (t.id === running.id ? running : t)) : [...listed, running]) : listed;
  const runningId = running && running.session_id === sid && !isFinalTurn(running) ? running.id : (listed.find((t) => t.status === 'running')?.id ?? null);

  // Poll the running turn until final: its stages fill the glass box as they finish.
  useEffect(() => {
    if (!runningId || !source.canAsk) return;
    const ctl = new AbortController();
    poll(
      async (signal) => {
        const t = await source.turn(runningId, signal);
        setRunning(t);
        return t;
      },
      isFinalTurn,
      { signal: ctl.signal },
    ).then(
      () => {
        setTurnsNonce((n) => n + 1);
        settled.current();
      },
      (e: unknown) => {
        if (!ctl.signal.aborted) setError(asError(e));
      },
    );
    return () => ctl.abort();
  }, [runningId, source, setError]);

  const ask = useCallback(
    async (message: string, thinking: boolean) => {
      if (!sid) return;
      setError(null);
      try {
        const acc = await source.startTurn(sid, { message, thinking });
        setRunning(TurnSchema.parse({ id: acc.id, session_id: acc.session_id, seq: acc.seq, status: acc.status, question: message, thinking }));
      } catch (e) {
        setError(asError(e));
        throw e;
      }
    },
    [sid, source, setError],
  );

  const refreshDocs = useCallback(() => setDocsNonce((n) => n + 1), []);

  return {
    documents,
    docs,
    turns: list,
    turnsResource: turns,
    memory: sid ? memory : null,
    runningId,
    error,
    setError,
    ask,
    refreshDocs,
  };
}

