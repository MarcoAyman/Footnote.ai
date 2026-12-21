import { Chip, ErrorState, Skeleton } from '../../design/primitives';
import { forestCaption, measures, proofHead, providersColumns } from '../../content/proof';
import type { ResultsLatest } from '../../api/schemas';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { useTitle } from '../../app/useTitle';
import './proof.css';

type Value = { value: number; ci_low?: number | null; ci_high?: number | null; n?: number | null } | null | undefined;

const fmt = (v: Value) => (v ? v.value.toFixed(2) : '—');

function cell(latest: ResultsLatest | null, key: string, provider: string): Value {
  if (!latest || latest.placeholder) return null;
  return latest.metrics.find((m) => m.key === key)?.by_provider[provider];
}

/** Whisker on a 0..1 scale; dashed and empty while the interval does not exist. */
function Whisker({ v }: { v: Value }) {
  if (!v || v.ci_low == null || v.ci_high == null) return <span className="whisk whisk--none" aria-hidden="true" />;
  const pct = (x: number) => `${Math.min(100, Math.max(0, x * 100))}%`;
  return (
    <span className="whisk" aria-hidden="true">
      <i style={{ left: pct(v.ci_low), right: `calc(100% - ${pct(v.ci_high)})` }} />
      <b style={{ left: pct(v.value) }} />
    </span>
  );
}

/** Proof (route `/proof`). P5a shell: the forest table reads results/latest.json and shows "—" for anything unmeasured. */
export default function ProofView() {
  useTitle('Proof');
  const source = useSource();
  const res = useResource('latest', (s) => source.resultsLatest(s));
  const latest = res.status === 'ready' ? res.data : null;
  const missing = res.status === 'error' && res.error.code === 'snapshot_missing';
  const measured = latest !== null && !latest.placeholder;

  return (
    <div className="wrap proof">
      <div className="proof-grid">
        <header className="view-head">
          <h1 className="t-h2">
            {proofHead.title.lead} <em>{proofHead.title.em}</em>
          </h1>
          <p className="t-body">{proofHead.intro}</p>
          {!measured && (
            <Chip tone="pending" className="proof__pending">
              {proofHead.pending}
            </Chip>
          )}
          <dl className="hashline">
            <div>
              <dt>{proofHead.lock}</dt>
              <dd>{latest?.lock_sha256 ?? '—'}</dd>
            </div>
            <div>
              <dt>{proofHead.runs}</dt>
              <dd>{latest?.runs_per_provider ?? '—'}</dd>
            </div>
          </dl>
        </header>
        <div className="proof__table">
          {res.status === 'loading' && <Skeleton lines={6} label="Loading results" />}
          {res.status === 'error' && !missing && <ErrorState title="The results file did not load" message={res.error.message} code={res.error.code} onRetry={res.reload} />}
          {(res.status === 'ready' || missing) && (
            <table className="forest">
              <caption>{forestCaption}</caption>
              <thead>
                <tr>
                  <th scope="col">Measure</th>
                  {providersColumns.map((p) => (
                    <th scope="col" key={p.key}>
                      {p.label}
                    </th>
                  ))}
                  <th scope="col" className="ci">
                    Interval (Local)
                  </th>
                </tr>
              </thead>
              <tbody>
                {measures.map((m) => (
                  <tr key={m.key}>
                    <th scope="row">{m.label}</th>
                    {providersColumns.map((p) => (
                      <td key={p.key} className="v tabular">
                        {fmt(cell(latest, m.key, p.key))}
                      </td>
                    ))}
                    <td className="ci">
                      <Whisker v={cell(latest, m.key, 'ollama')} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
