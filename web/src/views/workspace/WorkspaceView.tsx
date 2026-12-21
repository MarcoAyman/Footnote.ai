import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router';
import { isApiError, type ApiError } from '../../api/errors';
import type { Session } from '../../api/schemas';
import { useResource, type Resource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { useTitle } from '../../app/useTitle';
import { ErrorState, FootnoteThread, Tabs } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import { AskBar, SuggestedQuestions } from '../../features/chat/AskBar';
import { Commentary, type ActiveFootnote } from '../../features/chat/Commentary';
import { AttachSamples } from '../../features/documents/AttachSamples';
import { DocumentShelf } from '../../features/documents/DocumentShelf';
import { UploadDrop } from '../../features/documents/UploadDrop';
import { PageViewer } from '../../features/evidence/PageViewer';
import { IngestTrace } from '../../features/glassbox/IngestTrace';
import { MemoryPanel } from '../../features/glassbox/MemoryPanel';
import { PipelinePanel } from '../../features/glassbox/PipelinePanel';
import { RequestPanel } from '../../features/glassbox/RequestPanel';
import { ProviderToggle, ThinkingSwitch } from '../../features/sessions/ProviderToggle';
import type { ProviderChoice } from '../../features/sessions/providers';
import { SessionBar } from '../../features/sessions/SessionBar';
import { useGroupResource, useWorkspaceData } from './useWorkspaceData';
import './workspace.css';

type Pane = 'answer' | 'evidence' | 'glass';
type GlassTab = 'pipeline' | 'request' | 'memory';

/**
 * Workspace (route `/app`): answer, evidence and glass box side by side (one pane at a time at ≤ 1040 px). State
 * lives in the URL (`?s=<session>&t=<turn>`). A footnote opens its page in the evidence pane and a thread of ink runs
 * from the superscript to the marked quote; the glass box shows every stage of the selected turn.
 */
export default function WorkspaceView() {
  useTitle(copy.title);
  const source = useSource();
  const [params, setParams] = useSearchParams();
  const sidParam = params.get('s');
  const tidParam = params.get('t');
  const setUrl = useCallback(
    (s: string | null, t: string | null = null) => {
      const p = new URLSearchParams();
      if (s) p.set('s', s);
      if (t) p.set('t', t);
      setParams(p, { replace: true });
    },
    [setParams],
  );

  const sessions = useGroupResource('sessions', 0, (s) => source.sessions(s));
  const providers = useResource('providers', (s) => source.providers(s));
  const library = useResource(source.canAsk ? 'library' : null, (s) => source.library(s));
  // A session created here shows at once, before the list reload brings it (so the URL never bounces back).
  const [created, setCreated] = useState<Session[]>([]);
  const loaded = sessions.status === 'ready' ? sessions.data : null;
  const list = useMemo(() => [...created.filter((c) => !loaded?.some((x) => x.id === c.id)), ...(loaded ?? [])], [created, loaded]);
  const sessionsView: Resource<Session[]> = sessions.status === 'ready' ? { ...sessions, data: list } : sessions;
  const session = list.find((x) => x.id === sidParam) ?? null;
  const sid = session?.id ?? null;

  // Open the most recent session when the URL names none (or one that is gone).
  useEffect(() => {
    if (sessions.status !== 'ready') return;
    const first = list[0];
    if (!list.some((x) => x.id === sidParam) && (first || sidParam)) setUrl(first?.id ?? null);
  }, [sessions.status, list, sidParam, setUrl]);

  const data = useWorkspaceData(source, sid, sessions.reload);
  const { documents, turns } = data;

  const [override, setOverride] = useState<{ sid: string | null; provider?: ProviderChoice; thinking?: boolean } | null>(null);
  const own = override && override.sid === sid ? override : null;
  const provider: ProviderChoice = own?.provider ?? session?.provider ?? 'ollama';
  const thinking = own?.thinking ?? session?.thinking ?? false;
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const [pane, setPane] = useState<Pane>('answer');
  const [tab, setTab] = useState<GlassTab>('pipeline');
  const [traceDoc, setTraceDoc] = useState<string | null>(null);
  const [active, setActive] = useState<ActiveFootnote | null>(null);
  const [draft, setDraft] = useState('');
  const askRef = useRef<HTMLTextAreaElement>(null);

  const guard = async (fn: () => Promise<void>) => {
    setActionError(null);
    try {
      await fn();
    } catch (e) {
      if (isApiError(e)) setActionError(e);
      throw e;
    }
  };
  const quiet = (fn: () => Promise<void>) => guard(fn).catch(() => undefined);

  const ensureSession = async (): Promise<string> => {
    if (sid) return sid;
    const s = await source.createSession({ provider, thinking });
    setCreated((c) => [s, ...c]);
    setUrl(s.id);
    sessions.reload();
    return s.id;
  };

  const changeSetting = (patch: { provider?: ProviderChoice; thinking?: boolean }) => {
    setOverride({ ...own, ...patch, sid });
    if (!sid || !source.canAsk) return;
    void quiet(async () => {
      await source.patchSession(sid, patch);
      sessions.reload();
    });
  };

  // Footnote → page: the active citation and the thread's two ends.
  const activeTurn = active ? turns.find((t) => t.id === active.turnId) : undefined;
  const cite = activeTurn?.citations.find((c) => c.n === active?.n && c.verified);
  const activeDoc = cite ? documents.find((d) => d.id === cite.document_id) : undefined;
  const bodyRef = useRef<HTMLDivElement>(null);
  const evRef = useRef<HTMLElement>(null);
  const [fromEl, setFromEl] = useState<Element | null>(null);
  const [toEl, setToEl] = useState<Element | null>(null);
  const [gutterX, setGutterX] = useState<number | undefined>(undefined);
  useLayoutEffect(() => {
    const el = active ? (bodyRef.current?.querySelector(`#turn-${CSS.escape(active.turnId)} .ws-c [data-fn="${active.n}"]`) ?? null) : null;
    setFromEl(el);
    setGutterX(evRef.current ? evRef.current.offsetLeft + 15 : undefined);
  }, [active, turns]);

  const glassTurn = turns.find((t) => t.id === tidParam) ?? turns.at(-1) ?? null;
  const tracing = documents.find((d) => d.id === traceDoc) ?? null;
  const compacting = session?.status === 'compacting' || (data.memory?.status === 'ready' && data.memory.data.compacting);
  const offReason = !source.canAsk
    ? copy.askOff
    : compacting
      ? copy.askCompacting
      : data.runningId
        ? copy.askRunning
        : !documents.some((d) => d.status === 'ready')
          ? copy.askNoDocs
          : null;
  const hasUploads = documents.some((d) => d.scope === 'session');
  const shownError = data.error ?? actionError;

  return (
    <div className="ws-view">
      <h1 className="sr-only">{copy.title}</h1>
      <div className="ws" data-provider={provider}>
        <div className="ws-top">
          <span className="ws-top__route">{copy.route}</span>
          <span className="ws-top__status">
            <i className="ws-dot" aria-hidden="true" />
            {copy.status[provider]}
          </span>
        </div>
        <div className="ws-ptabs" role="group" aria-label={copy.paneSwitch}>
          {(Object.keys(copy.panes) as Pane[]).map((p) => (
            <button key={p} type="button" aria-pressed={pane === p} onClick={() => setPane(p)}>
              {copy.panes[p]}
            </button>
          ))}
        </div>
        <div className="ws-body" data-pane={pane} ref={bodyRef}>
          <section className="ws-pane ws-pane--answer" aria-label={copy.panes.answer}>
            <div className="ws-ctl">
              <SessionBar
                sessions={sessionsView}
                currentId={sid}
                canEdit={source.canAsk}
                snapshot={source.mode === 'snapshot'}
                onSelect={(id) => {
                  setActive(null);
                  setTraceDoc(null);
                  setUrl(id);
                }}
                onNew={() =>
                  void quiet(async () => {
                    const s = await source.createSession({ provider, thinking });
                    setCreated((c) => [s, ...c]);
                    setActive(null);
                    setUrl(s.id);
                    sessions.reload();
                  })
                }
                onRename={(id, title) =>
                  guard(async () => {
                    await source.patchSession(id, { title });
                    sessions.reload();
                  })
                }
                onDelete={(id) =>
                  guard(async () => {
                    await source.deleteSession(id);
                    setCreated((c) => c.filter((x) => x.id !== id));
                    setActive(null);
                    setUrl(null);
                    sessions.reload();
                  })
                }
              />
              <ProviderToggle value={provider} providers={providers.data ?? []} confirmCloud={hasUploads} onChange={(p) => changeSetting({ provider: p })} />
              <ThinkingSwitch checked={thinking} onChange={(v) => changeSetting({ thinking: v })} />
              <div>
                <h2 className="t-label">{copy.documents}</h2>
                <DocumentShelf
                  documents={documents}
                  canEdit={source.canAsk}
                  tracing={traceDoc}
                  onTrace={(did) => {
                    setTraceDoc((cur) => (cur === did ? null : did));
                    setTab('pipeline');
                  }}
                  onDetach={(did) =>
                    void quiet(async () => {
                      if (!sid) return;
                      await source.detach(sid, did);
                      if (traceDoc === did) setTraceDoc(null);
                      data.refreshDocs();
                    })
                  }
                />
                {source.canAsk && (
                  <div className="ws-add">
                    <UploadDrop
                      disabled={false}
                      onUpload={async (file) => {
                        const id = await ensureSession();
                        await source.upload(id, file);
                        data.refreshDocs();
                      }}
                    />
                    <AttachSamples
                      disabled={false}
                      library={library.data ?? []}
                      present={documents.map((d) => d.name)}
                      onAttach={async (ids) => {
                        const id = await ensureSession();
                        await source.attach(id, ids);
                        data.refreshDocs();
                      }}
                      onUpload={async (file) => {
                        const id = await ensureSession();
                        await source.upload(id, file);
                        data.refreshDocs();
                      }}
                    />
                  </div>
                )}
              </div>
            </div>
            <div className="ws-commentary">
              {sid && data.turnsResource.status === 'error' && (
                <ErrorState title="Turns did not load" message={data.turnsResource.error.message} code={data.turnsResource.error.code} onRetry={data.turnsResource.reload} />
              )}
              {turns.length === 0 && data.turnsResource.status !== 'error' && (
                <ErrorState kind="empty" title={sid ? copy.noTurns : copy.noSessions} message={sid ? copy.noTurnsText : source.canAsk ? copy.noSessionsText : copy.snapshotNoSession} />
              )}
              <Commentary
                turns={turns}
                active={active}
                selectedTurn={glassTurn?.id ?? null}
                onFootnote={(turnId, n) => setActive({ turnId, n })}
                onSelectTurn={(turnId) => setUrl(sid, turnId)}
              />
              {shownError && (
                <ErrorState
                  title={shownError.message}
                  code={shownError.code}
                  requestId={shownError.requestId ?? undefined}
                  onRetry={() => {
                    data.setError(null);
                    setActionError(null);
                  }}
                />
              )}
              {source.canAsk && turns.length === 0 && documents.length > 0 && (
                <SuggestedQuestions
                  onPick={(q) => {
                    setDraft(q);
                    askRef.current?.focus();
                  }}
                />
              )}
              <AskBar
                ref={askRef}
                offReason={offReason}
                value={draft}
                onChange={setDraft}
                onSend={async (m) => {
                  await data.ask(m, thinking);
                  setDraft('');
                }}
              />
            </div>
          </section>
          <section className="ws-pane ws-pane--evidence" aria-label={copy.evidence} ref={evRef}>
            {cite && activeTurn ? (
              <PageViewer
                key={`${activeTurn.id}:${cite.n}`}
                cite={cite}
                siblings={activeTurn.citations.filter((c) => c.verified)}
                sessionId={sid}
                turnId={activeTurn.id}
                sessionScoped={activeDoc ? activeDoc.scope === 'session' : true}
                pages={activeDoc?.pages ?? null}
                onTarget={setToEl}
              />
            ) : (
              <>
                <div className="ws-ev-bar">
                  <span>{copy.evidence}</span>
                  <span>{copy.noPage}</span>
                </div>
                <div className="ws-ev-empty">
                  <p>{copy.evidenceEmpty}</p>
                </div>
              </>
            )}
          </section>
          <section className="ws-pane ws-pane--glass" aria-label={copy.glassBox}>
            <Tabs
              label={copy.glassBox}
              className="ws-tabs"
              selected={tab}
              onSelect={(id) => setTab(id as GlassTab)}
              items={[
                {
                  id: 'pipeline',
                  label: copy.tabs.pipeline,
                  content: tracing ? (
                    <IngestTrace doc={tracing} sessionId={sid} onClose={() => setTraceDoc(null)} />
                  ) : (
                    <PipelinePanel key={glassTurn?.id ?? 'none'} turn={glassTurn} canReplay={source.mode === 'snapshot'} />
                  ),
                },
                { id: 'request', label: copy.tabs.request, content: <RequestPanel turn={glassTurn} providers={providers.data ?? []} /> },
                { id: 'memory', label: copy.tabs.memory, content: <MemoryPanel memory={data.memory} turn={glassTurn} /> },
              ]}
            />
          </section>
          {cite && <FootnoteThread containerRef={bodyRef} from={fromEl} to={toEl} gutterX={gutterX} />}
        </div>
      </div>
    </div>
  );
}
