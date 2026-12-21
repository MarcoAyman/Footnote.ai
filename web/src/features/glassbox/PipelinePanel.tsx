import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { Turn } from '../../api/schemas';
import { Button, StageRow } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import type { StageSpec } from './detail';
import { arr, chunkLabels, citedChunks, detailOf, fmt, num, obj, recs, rowStatus, stageByName, str, type Rec } from './detail';

const ARMS = ['anchor', 'bm25', 'dense'] as const;

/** Q3: each arm's rank for the leaves any arm returned (top rows), cited leaves marked. */
export function ArmsTable({ turn }: { turn: Turn }) {
  const d = detailOf(turn, 'search');
  const arms = recs(d?.arms);
  const labels = chunkLabels(turn);
  const cited = citedChunks(turn.citations);
  const ranks = new Map<string, Partial<Record<string, number>>>();
  for (const a of arms) {
    const name = str(a.arm) ?? '';
    for (const h of recs(a.hits)) {
      const id = str(h.chunk_id);
      const r = num(h.rank);
      if (id && r !== null) ranks.set(id, { ...ranks.get(id), [name]: r });
    }
  }
  const best = (r: Partial<Record<string, number>>) => Math.min(...ARMS.map((a) => r[a] ?? Infinity));
  const rows = [...ranks.entries()].sort((a, b) => best(a[1]) - best(b[1])).slice(0, 8);
  const anchor = arms.find((a) => a.arm === 'anchor');
  const silent = !anchor || anchor.status !== 'ok' || recs(anchor.hits).length === 0;
  if (!rows.length) return <p>{copy.dash}</p>;
  return (
    <>
      <table className="ws-table">
        <caption className="sr-only">Rank of each leaf per search arm</caption>
        <thead>
          <tr>
            <th scope="col">leaf</th>
            {ARMS.map((a) => (
              <th key={a} scope="col">
                {copy.arms[a]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([id, r]) => (
            <tr key={id}>
              <th scope="row" className={cited.has(id) ? 'ws-hit' : undefined}>
                {labels.get(id) ?? id}
                {cited.has(id) && <span className="sr-only"> (cited)</span>}
              </th>
              {ARMS.map((a) => (
                <td key={a} className={r[a] === 1 ? 'ws-top1' : undefined}>
                  {r[a] ?? '·'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {silent && <p>{copy.armsSilent}</p>}
    </>
  );
}

/** Q4: the fused list in rank order with the arms that returned each leaf, and the evidence grade. */
export function FusionList({ turn }: { turn: Turn }) {
  const d = detailOf(turn, 'fuse');
  const labels = chunkLabels(turn);
  const fused = recs(d?.fused).slice(0, 6);
  const grade = str(obj(d?.grade)?.grade);
  return (
    <>
      <p>{copy.fused}</p>
      {fused.length > 0 && (
        <ol className="ws-fused">
          {fused.map((f) => {
            const id = str(f.chunk_id) ?? '';
            const by = Object.entries(obj(f.ranks) ?? {})
              .map(([arm, r]) => `${copy.arms[arm as keyof typeof copy.arms] ?? arm} ${String(r)}`)
              .join(' · ');
            return (
              <li key={id}>
                <b>{labels.get(id) ?? id}</b> <span className="ws-dim">{by}</span>
              </li>
            );
          })}
        </ol>
      )}
      <p>
        {copy.grade} <b className={grade === 'ok' ? 'ws-ok' : grade ? 'ws-warn' : undefined}>{grade ?? copy.dash}</b>
      </p>
    </>
  );
}

/** Q5 CONTEXT: the passages exactly as the model receives them. */
export function ContextCards({ turn }: { turn: Turn }) {
  const passages = recs(detailOf(turn, 'select')?.passages);
  if (!passages.length) return null;
  return (
    <div className="ws-context">
      {passages.map((p) => (
        <figure key={str(p.label) ?? str(p.chunk_id) ?? ''}>
          <figcaption>
            <b>[{str(p.label)}]</b> {str(p.trail) ?? str(p.anchor_label) ?? ''} · S. {str(p.printed_page) ?? fmt(p.page_start)}
          </figcaption>
          <pre lang="de">{str(p.text)}</pre>
        </figure>
      ))}
    </div>
  );
}

function Intake({ d }: { d: Rec }) {
  return (
    <p>
      language <b>{str(d.language) ?? copy.dash}</b> · scope <b>{fmt(d.scope_count)} documents</b> · turn {fmt(d.seq)} · thinking{' '}
      <b>{d.thinking ? 'on' : 'off'}</b>
    </p>
  );
}

function Rewrite({ d }: { d: Rec }) {
  return d.ran ? (
    <p>
      query used: <b>{str(d.query)}</b>
      {arr(d.source_turns).length > 0 && ` · from turns ${arr(d.source_turns).join(', ')}`}
    </p>
  ) : (
    <p>not run{str(d.code) ? ` (${str(d.code)})` : ''}: the question goes in as asked</p>
  );
}

function Filters({ d }: { d: Rec }) {
  const anchors = recs(obj(d.anchors)?.anchors).map((a) => str(a.label));
  const laws = recs(obj(d.anchors)?.laws).map((l) => str(l.abbr));
  const checks = recs(d.law_checks);
  const refusal = obj(d.refusal);
  return (
    <>
      <p>
        anchors named in the question: <b>{anchors.length ? anchors.join(', ') : 'none'}</b>
        {laws.length > 0 && (
          <>
            {' '}
            · laws <b>{laws.join(', ')}</b>
          </>
        )}
      </p>
      {checks.map((c) => (
        <p key={str(c.abbr) ?? ''}>
          {str(c.abbr)}: <b className={c.status === 'held' ? 'ws-ok' : 'ws-seal'}>{str(c.status)?.replaceAll('_', ' ')}</b>
        </p>
      ))}
      {refusal?.refuse === true && <p className="ws-seal">stopped here · {arr(refusal.codes).join(', ')}</p>}
    </>
  );
}

function Select({ d }: { d: Rec }) {
  const passages = recs(d.passages);
  const skipped = recs(d.skipped);
  return (
    <>
      {passages.map((p) => (
        <p key={str(p.label) ?? ''}>
          <b>[{str(p.label)}]</b> {str(p.anchor_label) ?? str(p.chunk_id)} · S. {str(p.printed_page) ?? fmt(p.page_start)}
          {p.level === 'parent' && <span className="ws-dim"> · widened to its parent</span>}
        </p>
      ))}
      <p className="ws-dim">
        context {fmt(d.used_tokens)} of {fmt(d.budget_tokens)} tokens{skipped.length ? ` · ${skipped.length} skipped` : ''}
      </p>
    </>
  );
}

function Verify({ d, turn }: { d: Rec; turn: Turn }) {
  const checks = recs(d.checks);
  const ok = checks.filter((c) => c.found && c.verbatim);
  const printed = turn.citations.filter((c) => c.verified).map((c) => c.n);
  return (
    <>
      <p className={ok.length === checks.length && checks.length ? 'ws-ok' : 'ws-warn'}>
        {ok.length} of {checks.length} quotes found on their page, character for character
      </p>
      {checks
        .filter((c) => !(c.found && c.verbatim))
        .map((c) => (
          <p key={String(c.n)} className="ws-seal">
            [{String(c.n)}] cut · {str(c.code) ?? (c.found ? 'not verbatim' : 'source not found')}
          </p>
        ))}
      <p>footnotes printed: {printed.length ? printed.join(', ') : 'none'}</p>
    </>
  );
}

function Refuse({ d }: { d: Rec }) {
  const dec = obj(d.decision);
  return (
    <p>
      outcome <b className={d.outcome === 'refused' ? 'ws-seal' : 'ws-ok'}>{str(d.outcome) ?? copy.dash}</b>
      {dec && arr(dec.codes).length > 0 && ` · ${arr(dec.codes).join(', ')}`}
    </p>
  );
}

/** The body of one pipeline stage, read from its detail. */
export function StageBlock({ turn, spec }: { turn: Turn; spec: StageSpec }) {
  const d = detailOf(turn, spec.stage);
  const rec = stageByName(turn, spec.stage);
  if (!rec) return null;
  const body: Record<string, (() => ReactNode) | undefined> = {
    intake: () => d && <Intake d={d} />,
    rewrite: () => d && <Rewrite d={d} />,
    anchors: () => d && <Filters d={d} />,
    search: () => <ArmsTable turn={turn} />,
    fuse: () => <FusionList turn={turn} />,
    select: () =>
      d && (
        <>
          <Select d={d} />
          <ContextCards turn={turn} />
        </>
      ),
    verify: () => d && <Verify d={d} turn={turn} />,
    refuse: () => d && <Refuse d={d} />,
  };
  const content = body[spec.stage]?.();
  return (
    <>
      {content}
      {!content && rec.notes.length > 0 && <p className="ws-dim">{rec.notes.join(' · ')}</p>}
    </>
  );
}

const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

/**
 * Pipeline tab: Q0–Q5, Q8, Q9 of the selected turn. In snapshot mode the stages can replay with recorded timings.
 * The caller keys it by turn id, so a new turn starts without a replay in progress.
 */
export function PipelinePanel({ turn, canReplay }: { turn: Turn | null; canReplay: boolean }) {
  const specs = copy.queryStages.filter((s) => s.tab === 'pipeline');
  const [shown, setShown] = useState<number | null>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const replay = () => {
    if (!turn || reduced()) return setShown(null);
    const step = (i: number) => {
      setShown(i);
      if (i >= specs.length) return setShown(null);
      const ms = stageByName(turn, specs[i]?.stage ?? '')?.ms ?? 0;
      timer.current = window.setTimeout(() => step(i + 1), Math.min(900, Math.max(120, ms)));
    };
    step(0);
  };

  return (
    <div className="ws-stages">
      {canReplay && turn && (
        <Button variant="quiet" size="sm" onClick={replay} className="ws-replay">
          {copy.replay}
        </Button>
      )}
      {!turn && <p className="ws-gb-empty">{copy.noTurn}</p>}
      {specs.map((spec, i) => {
        const hidden = shown !== null && i >= shown;
        const rec = stageByName(turn, spec.stage);
        return (
          <StageRow key={spec.code} n={i + 1} name={spec.name} code={spec.code} status={rowStatus(turn, spec, hidden)} ms={rec && !hidden ? rec.ms : null}>
            {turn && !hidden && <StageBlock turn={turn} spec={spec} />}
          </StageRow>
        );
      })}
    </div>
  );
}
