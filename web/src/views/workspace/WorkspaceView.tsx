import { useState } from 'react';
import { Button, Chip, ErrorState, Gauge, Kbd, MarginNumber, SegmentedToggle, Skeleton, StageRow, Switch, Tabs } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { useTitle } from '../../app/useTitle';
import './workspace.css';

type Provider = 'ollama' | 'nvidia';
type Pane = 'answer' | 'evidence' | 'glass';

function StageList({ tab }: { tab: string }) {
  const rows = copy.queryStages.filter((s) => s.tab === tab);
  return (
    <div className="ws-stages">
      {rows.map((s, i) => (
        <StageRow key={s.code} n={i + 1} name={s.name} code={s.code} status="idle" ms={null} />
      ))}
    </div>
  );
}

/**
 * Workspace (route `/app`). P5a shell: the three panes (answer, evidence, glass box) with their controls and empty
 * states. The P5b workspace builder replaces the bodies with features/sessions, documents, chat, evidence, glassbox
 * on recorded real bodies.
 */
export default function WorkspaceView() {
  useTitle(copy.title);
  const source = useSource();
  const sessions = useResource('sessions', (s) => source.sessions(s));
  const [provider, setProvider] = useState<Provider>('ollama');
  const [thinking, setThinking] = useState(false);
  const [pane, setPane] = useState<Pane>('answer');

  return (
    <div className="ws-view">
      <h1 className="sr-only">{copy.title}</h1>
      <div className="ws" data-provider={provider}>
        <div className="ws-top">
          <span className="ws-top__route">/app</span>
          <span className="ws-top__status">
            <i className="ws-dot" aria-hidden="true" />
            {copy.status[provider]}
          </span>
        </div>
        <div className="ws-ptabs" role="group" aria-label="Workspace panes">
          {(Object.keys(copy.panes) as Pane[]).map((p) => (
            <button key={p} type="button" aria-pressed={pane === p} onClick={() => setPane(p)}>
              {copy.panes[p]}
            </button>
          ))}
        </div>
        <div className="ws-body" data-pane={pane}>
          <section className="ws-pane ws-pane--answer" aria-label={copy.panes.answer}>
            <div className="ws-ctl">
              <div>
                <div className="ws-lbl-row">
                  <h2 className="t-label">{copy.sessions}</h2>
                  <Button variant="quiet" size="sm" disabled={!source.canAsk}>
                    {copy.newSession}
                  </Button>
                </div>
                {sessions.status === 'loading' && <Skeleton lines={2} label="Loading sessions" />}
                {sessions.status === 'error' && <ErrorState title="Sessions did not load" message={sessions.error.message} code={sessions.error.code} onRetry={sessions.reload} />}
                {sessions.status === 'ready' &&
                  (sessions.data.length === 0 ? (
                    <p className="ws-muted">{copy.noSessions}</p>
                  ) : (
                    <ul className="ws-sessions">
                      {sessions.data.map((s, i) => (
                        <li key={s.id}>
                          <button type="button" aria-current={i === 0}>
                            <span>{s.title}</span>
                            <span className="t-mono">{s.turn_count} turns</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  ))}
              </div>
              <div>
                <h2 className="t-label" id="prov-lbl">
                  {copy.provider}
                </h2>
                <SegmentedToggle
                  className="ws-seg"
                  label={copy.provider}
                  value={provider}
                  onChange={setProvider}
                  hint={copy.providerHint[provider]}
                  options={[
                    { value: 'ollama', label: copy.providerOptions.ollama },
                    { value: 'nvidia', label: copy.providerOptions.nvidia },
                  ]}
                />
              </div>
              <Switch checked={thinking} onChange={setThinking} label={copy.thinking} />
              <div>
                <h2 className="t-label">{copy.documents}</h2>
                <div className="ws-docs">
                  <Chip>{copy.attach}</Chip>
                </div>
              </div>
            </div>
            <div className="ws-commentary">
              <MarginNumber n={1} />
              <ErrorState kind="empty" title={copy.noSessions} message={copy.noSessionsText} />
              <div className="ws-askbar" aria-disabled="true">
                <span>{source.canAsk ? copy.ask : copy.askOff}</span>
                <Kbd>Enter</Kbd>
              </div>
            </div>
          </section>
          <section className="ws-pane ws-pane--evidence" aria-label={copy.evidence}>
            <div className="ws-ev-bar">
              <span>{copy.evidence}</span>
              <span>no page open</span>
            </div>
            <div className="ws-ev-empty">
              <p>{copy.evidenceEmpty}</p>
            </div>
          </section>
          <section className="ws-pane ws-pane--glass" aria-label={copy.glassBox}>
            <Tabs
              label={copy.glassBox}
              className="ws-tabs"
              items={[
                { id: 'pipeline', label: copy.tabs.pipeline, content: <StageList tab="pipeline" /> },
                { id: 'request', label: copy.tabs.request, content: <StageList tab="request" /> },
                {
                  id: 'memory',
                  label: copy.tabs.memory,
                  content: (
                    <div className="ws-stages">
                      <StageRow n={1} name="Tracker" status="idle">
                        <Gauge value={null} label="History the next request would carry" />
                      </StageRow>
                      <StageList tab="memory" />
                    </div>
                  ),
                },
              ]}
            />
          </section>
        </div>
      </div>
    </div>
  );
}
