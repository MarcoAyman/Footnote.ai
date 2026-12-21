import type { Document } from '../../api/schemas';
import { cx } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';

export interface DocumentShelfProps {
  documents: Document[];
  canEdit: boolean;
  /** The document whose ingest trace the glass box shows. */
  tracing: string | null;
  onTrace: (did: string) => void;
  onDetach: (did: string) => void;
}

const tone = (d: Document) => (d.status === 'failed' ? 'seal' : d.status === 'ready' ? (d.searchable ? 'ok' : 'warn') : 'pending');

/** The session's documents as chips: name, pages, status in words. A chip opens its ingest trace in the glass box. */
export function DocumentShelf({ documents, canEdit, tracing, onTrace, onDetach }: DocumentShelfProps) {
  const working = documents.filter((d) => d.status === 'queued' || d.status === 'processing');
  return (
    <>
      {documents.length === 0 && <p className="ws-muted">{copy.noDocuments}</p>}
      {documents.length > 0 && (
        <ul className="ws-docs">
          {documents.map((d) => (
            <li key={d.id} className={cx('ws-doc', `ws-doc--${tone(d)}`)}>
              <button type="button" className="ws-doc__open" aria-pressed={tracing === d.id} onClick={() => onTrace(d.id)}>
                <span className="sr-only">{copy.traceOpen}</span>
                <span className="ws-doc__name">{d.name}</span>
                <i>
                  {d.status === 'ready' ? copy.docPages(d.pages) : copy.docStatus[d.status]}
                  {d.status === 'processing' && d.stage ? ` · ${d.stage}` : ''}
                  {d.status === 'ready' && !d.searchable ? ' · not searchable' : ''}
                </i>
              </button>
              {canEdit && (
                <button type="button" className="ws-doc__x" onClick={() => onDetach(d.id)}>
                  <span aria-hidden="true">×</span>
                  <span className="sr-only">{copy.detach(d.name)}</span>
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <p className="sr-only" aria-live="polite">
        {working.map((d) => copy.docProgress(d.name, copy.docStatus[d.status], d.stage)).join('; ')}
      </p>
    </>
  );
}
