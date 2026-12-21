import type { Memory, Turn } from '../../api/schemas';
import type { Resource } from '../../api/useResource';
import { ErrorState, Gauge, Skeleton, StageRow } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import { fmt, json, obj, specOf, stageByName } from './detail';

const pct = (x: number) => `${Math.round(x * 100)}%`;

/** Memory tab (Q10): the tracker gauge with the compaction line, compaction state, the note stack and full turns. */
export function MemoryPanel({ memory, turn }: { memory: Resource<Memory> | null; turn: Turn | null }) {
  const q10 = specOf('store');
  const store = obj(stageByName(turn, 'store')?.detail) ?? obj(turn?.memory);
  const m = memory?.status === 'ready' ? memory.data : null;
  const fill = m && m.projected_tokens !== null && m.window_tokens > 0 ? m.projected_tokens / m.window_tokens : null;
  return (
    <div className="ws-stages">
      {memory === null && <p className="ws-gb-empty">{copy.noTurn}</p>}
      {memory?.status === 'loading' && <Skeleton lines={2} label="Loading memory" />}
      {memory?.status === 'error' && <ErrorState title="Memory did not load" message={memory.error.message} code={memory.error.code} onRetry={memory.reload} />}
      <StageRow n={1} name={copy.tracker} code={q10.code} status={m ? 'ok' : 'idle'}>
        <Gauge value={fill} line={m?.line ?? 0.7} lineLabel={m?.line_lowered ? copy.lineLowered(pct(m.line)) : undefined} label={copy.gaugeLabel} />
        {m && (
          <p>
            projected {fmt(m.projected_tokens)} of {fmt(m.window_tokens)} tokens · line at {fmt(m.line_tokens)}
          </p>
        )}
      </StageRow>
      <StageRow n={2} name={copy.compaction} code={q10.code} status={m?.compacting ? 'running' : m ? 'ok' : 'idle'}>
        <p>{m?.compacting ? copy.compactingNow : copy.compactionIdle}</p>
        {m && <p className="ws-dim">{copy.fullTurns(m.full_turns)}</p>}
      </StageRow>
      <StageRow n={3} name={copy.notes} code={q10.code} status={m ? 'ok' : 'idle'}>
        {m && m.notes.length === 0 && <p>{copy.noNotes}</p>}
        {m && m.notes.length > 0 && (
          <ol className="ws-notes">
            {m.notes.map((n) => (
              <li key={n.turn_seq}>
                <span className="ws-dim">turn {n.turn_seq}</span> {n.text}
                {n.sources.length > 0 && <span className="ws-dim"> · {n.sources.join(', ')}</span>}
              </li>
            ))}
          </ol>
        )}
      </StageRow>
      <StageRow n={4} name={copy.store} code={q10.code} status={store ? 'ok' : 'idle'} ms={stageByName(turn, 'store')?.ms ?? null}>
        {store && <pre className="ws-pre">{json(store)}</pre>}
        <p className="ws-dim">{copy.storeNote}</p>
      </StageRow>
    </div>
  );
}
