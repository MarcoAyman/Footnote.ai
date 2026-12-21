import { Fragment, useEffect, useState, type KeyboardEvent } from 'react';
import { ingestion, pipelines, query } from '../../content/architecture';
import { layoutPipelines, nameLines, runsText, type Mode, type Placed } from './layout';

const NARROW = '(max-width: 720px)';

function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(() => typeof window !== 'undefined' && !!window.matchMedia?.(NARROW).matches);
  useEffect(() => {
    const mq = window.matchMedia?.(NARROW);
    if (!mq) return;
    const on = () => setNarrow(mq.matches);
    mq.addEventListener?.('change', on);
    return () => mq.removeEventListener?.('change', on);
  }, []);
  return narrow;
}

function Node({ p, selected, onSelect }: { p: Placed; selected: boolean; onSelect: (code: string) => void }) {
  const s = p.stage;
  const lines = nameLines(s.name);
  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      onSelect(s.code);
    }
  };
  const cls = ['pn', `pn--${s.where}`, s.mark ? `pn--${s.mark}` : '', selected ? 'is-on' : ''].filter(Boolean).join(' ');
  return (
    <g className={cls} role="button" tabIndex={0} aria-pressed={selected} onClick={() => onSelect(s.code)} onKeyDown={onKey} transform={`translate(${p.x} ${p.y})`}>
      <rect className="pn__box" width={p.w} height={p.h} rx="2" />
      {/* one text element, tspans separated by real spaces, so the button's name reads "I0 Fetch + verify" */}
      <text>
        <tspan className="pn__code" x="8" y={p.wide ? 15 : p.h / 2 + 4}>
          {s.code}
        </tspan>
        {p.wide ? (
          lines.map((l, i) => (
            <Fragment key={i}>
              {' '}
              <tspan className="pn__name" x="8" y={31 + i * 13}>
                {l}
              </tspan>
            </Fragment>
          ))
        ) : (
          <>
            {' '}
            <tspan className="pn__name" x="48" y={p.h / 2 + 4}>
              {s.name}
            </tspan>
          </>
        )}
        {s.where === 'model' && (
          <>
            {' '}
            <tspan className="pn__cloud" x={p.w - 6} y={p.wide ? -6 : p.h / 2 + 4} textAnchor="end">
              ↗ NVIDIA
            </tspan>
          </>
        )}
      </text>
    </g>
  );
}

/**
 * The ingestion (I0–I9) and query (Q0–Q10) pipelines as one SVG. Each stage is a keyboard-reachable button; the
 * chosen one's input, output, glass-box view and failure behaviour are written out below. In Cloud mode the two
 * stages that call the session's model are marked with where their request goes.
 */
export function PipelineDiagram({ mode }: { mode: Mode }) {
  const narrow = useNarrow();
  const [sel, setSel] = useState('Q8');
  const L = layoutPipelines(ingestion, query, narrow);
  const refuse = L.refuse;
  const stage = [...ingestion, ...query].find((s) => s.code === sel) ?? query[8];
  const d = pipelines.detail;
  return (
    <div className="pipes">
      <svg className="pipes__svg" viewBox={`0 0 ${L.width} ${L.height}`} role="group" aria-label={pipelines.diagramLabel}>
        <defs>
          <marker id="pipe-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 L8 4 L0 8 z" className="pipes__arrowhead" />
          </marker>
        </defs>
        {L.labels.map((l) => (
          <text key={l.text} className="pipes__label" x={l.x} y={l.y}>
            {l.text}
          </text>
        ))}
        {L.rails.map((r, i) => (
          <path key={i} className="pipes__rail" d={r} markerEnd="url(#pipe-arrow)" />
        ))}
        {L.store && (
          <g className="pipes__store" aria-hidden="true">
            <path d={L.store.d} markerEnd="url(#pipe-arrow)" />
            <text x={L.store.lx} y={L.store.ly}>
              {L.store.text}
            </text>
          </g>
        )}
        {refuse && (
          <g className="pipes__refuse" aria-hidden="true">
            {refuse.paths.map((p, i) => (
              <path key={i} d={p} markerEnd={i === refuse.paths.length - 1 ? 'url(#pipe-arrow)' : undefined} />
            ))}
            <text x={refuse.lx} y={refuse.ly}>
              {refuse.text}
            </text>
          </g>
        )}
        {L.nodes.map((p) => (
          <Node key={p.stage.code} p={p} selected={p.stage.code === sel} onSelect={setSel} />
        ))}
      </svg>
      <ul className="pipes__legend" aria-label="Legend">
        {(['local', 'model', 'store', 'refuse', 'verify'] as const).map((k) => (
          <li key={k} className={`lg lg--${k}`}>
            <i aria-hidden="true" />
            {pipelines.legend[k]}
          </li>
        ))}
      </ul>
      {stage && (
        <div className="pd" aria-live="polite">
          <div className="pd__head">
            <span className="pd__code">{stage.code}</span>
            <h3 className="t-h3">{stage.name}</h3>
            <p>{stage.purpose}</p>
          </div>
          <dl className="pd__grid">
            <div>
              <dt>{d.input}</dt>
              <dd>{stage.input}</dd>
            </div>
            <div>
              <dt>{d.output}</dt>
              <dd>{stage.output}</dd>
            </div>
            <div>
              <dt>{d.glass}</dt>
              <dd>{stage.glass}</dd>
            </div>
            <div>
              <dt>{d.fails}</dt>
              <dd>{stage.fails}</dd>
            </div>
            <div className={stage.where === 'model' && mode === 'nvidia' ? 'pd__runs is-cloud' : 'pd__runs'}>
              <dt>{d.runs}</dt>
              <dd>{runsText(stage, mode)}</dd>
            </div>
          </dl>
        </div>
      )}
    </div>
  );
}
