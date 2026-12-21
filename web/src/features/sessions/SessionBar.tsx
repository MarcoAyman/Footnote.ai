import { useId, useState, type FormEvent } from 'react';
import type { Session } from '../../api/schemas';
import type { Resource } from '../../api/useResource';
import { Button, ErrorState, Skeleton } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';

export interface SessionBarProps {
  sessions: Resource<Session[]>;
  currentId: string | null;
  canEdit: boolean;
  /** Snapshot mode: say that no session was recorded instead of inviting to start one. */
  snapshot: boolean;
  onSelect: (sid: string) => void;
  onNew: () => void;
  onRename: (sid: string, title: string) => Promise<void>;
  onDelete: (sid: string) => Promise<void>;
}

/** The session list with turn counts, `+ New`, rename and delete (with a confirm step) on the current session. */
export function SessionBar({ sessions, currentId, canEdit, snapshot, onSelect, onNew, onRename, onDelete }: SessionBarProps) {
  const [mode, setMode] = useState<'idle' | 'rename' | 'delete'>('idle');
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const fieldId = useId();
  const current = sessions.data?.find((s) => s.id === currentId) ?? null;

  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
      setMode('idle');
    } finally {
      setBusy(false);
    }
  };
  const submitRename = (e: FormEvent) => {
    e.preventDefault();
    const title = draft.trim();
    if (current && title) void act(() => onRename(current.id, title));
  };

  return (
    <div>
      <div className="ws-lbl-row">
        <h2 className="t-label">{copy.sessions}</h2>
        <Button variant="quiet" size="sm" disabled={!canEdit} onClick={onNew}>
          {copy.newSession}
        </Button>
      </div>
      {sessions.status === 'loading' && <Skeleton lines={2} label="Loading sessions" />}
      {sessions.status === 'error' && <ErrorState title="Sessions did not load" message={sessions.error.message} code={sessions.error.code} onRetry={sessions.reload} />}
      {sessions.status === 'ready' && sessions.data.length === 0 && <p className="ws-muted">{snapshot ? copy.snapshotNoSession : copy.noSessionsText}</p>}
      {sessions.status === 'ready' && sessions.data.length > 0 && (
        <ul className="ws-sessions">
          {sessions.data.map((s) => (
            <li key={s.id}>
              <button type="button" aria-current={s.id === currentId} onClick={() => onSelect(s.id)}>
                <span>{s.title}</span>
                <span className="t-mono">{copy.turnCount(s.turn_count)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {current && canEdit && mode === 'idle' && (
        <div className="ws-sess-actions">
          <Button
            variant="quiet"
            size="sm"
            aria-label={copy.renameLabel(current.title)}
            onClick={() => {
              setDraft(current.title);
              setMode('rename');
            }}
          >
            {copy.rename}
          </Button>
          <Button variant="quiet" size="sm" aria-label={copy.deleteLabel(current.title)} onClick={() => setMode('delete')}>
            {copy.delete}
          </Button>
        </div>
      )}
      {current && mode === 'rename' && (
        <form className="ws-sess-form" onSubmit={submitRename}>
          <label htmlFor={fieldId} className="sr-only">
            {copy.renameField}
          </label>
          <input
            id={fieldId}
            className="ws-input"
            value={draft}
            maxLength={200}
            autoFocus
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => e.key === 'Escape' && setMode('idle')}
          />
          <Button size="sm" type="submit" disabled={busy || !draft.trim()}>
            {copy.save}
          </Button>
          <Button variant="quiet" size="sm" onClick={() => setMode('idle')}>
            {copy.cancel}
          </Button>
        </form>
      )}
      {current && mode === 'delete' && (
        <div className="ws-confirm" role="group" aria-label={copy.deleteLabel(current.title)}>
          <p>{copy.deleteConfirm(current.title)}</p>
          <div className="ws-confirm__row">
            <Button variant="seal" size="sm" disabled={busy} autoFocus onClick={() => void act(() => onDelete(current.id))}>
              {copy.deleteYes}
            </Button>
            <Button variant="quiet" size="sm" onClick={() => setMode('idle')}>
              {copy.cancel}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
