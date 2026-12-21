import type { Document } from '../../api/schemas';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { Button, ErrorState, Skeleton, StageRow } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';

/** The ingest trace of one document (`/documents/{id}/trace`): one StageRow per recorded stage. */
export function IngestTrace({ doc, sessionId, onClose }: { doc: Document; sessionId: string | null; onClose: () => void }) {
  const source = useSource();
  const trace = useResource(`trace:${doc.id}:${doc.status}`, (s) => source.trace(doc.id, s, { sessionId: doc.scope === 'session' ? sessionId : null }));
  return (
    <section className="ws-ingest" aria-label={copy.ingestHead(doc.name)}>
      <div className="ws-ingest__head">
        <h3 className="t-label">{copy.ingestHead(doc.name)}</h3>
        <Button variant="quiet" size="sm" onClick={onClose}>
          {copy.ingestClose}
        </Button>
      </div>
      {trace.status === 'loading' && <Skeleton lines={3} label="Loading the ingest trace" />}
      {trace.status === 'error' &&
        (trace.error.code === 'snapshot_missing' ? (
          <ErrorState kind="pending" title={copy.ingestEmpty} />
        ) : (
          <ErrorState title="The trace did not load" message={trace.error.message} code={trace.error.code} requestId={trace.error.requestId ?? undefined} onRetry={trace.reload} />
        ))}
      {trace.status === 'ready' && trace.data.stages.length === 0 && <p className="ws-dim">{copy.ingestEmpty}</p>}
      {trace.status === 'ready' &&
        trace.data.stages.map((s, i) => (
          <StageRow key={`${s.index}-${s.name}`} n={i + 1} name={s.name} code={`I${s.index}`} status={s.status} ms={s.ms}>
            {s.notes.length > 0 && <p className="ws-dim">{s.notes.join(' · ')}</p>}
          </StageRow>
        ))}
    </section>
  );
}
