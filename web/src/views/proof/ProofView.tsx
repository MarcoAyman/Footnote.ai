import { Chip, ErrorState, Skeleton } from '../../design/primitives';
import {
  forestCaption,
  headlineCards,
  measures,
  noRun,
  noProviderRun,
  noSliceRun,
  preregLinks,
  preregNote,
  proofHead,
  providersColumns,
  questionTypes,
  sections,
  sliceMeasures,
  tables,
  targetsNote,
  typeMeasures,
} from '../../content/proof';
import type { ResultsLatest, ResultsTable } from '../../api/schemas';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { useTitle } from '../../app/useTitle';
import { cell, cellText, fmt, fmtCi, sliceKey, typeKey, type Value } from './results-model';
import './proof.css';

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

/** The headline provider: the one the exported run names (`latest.provider`), else Local (the pre-registered one). */
function headlineKey(latest: ResultsLatest | null): string {
  const p = latest && !latest.placeholder ? latest.provider : null;
  return providersColumns.some((c) => c.key === p) ? (p as string) : 'ollama';
}
const labelOf = (key: string) => providersColumns.find((c) => c.key === key)?.label ?? key;

/** One headline measure: the headline provider's value large, the other provider's beside it. */
function HeadlineCard({ latest, mkey }: { latest: ResultsLatest | null; mkey: string }) {
  const m = measures.find((x) => x.key === mkey);
  if (!m) return null;
  const head = headlineKey(latest);
  const other = providersColumns.find((c) => c.key !== head)?.key ?? 'nvidia';
  const main = cell(latest, mkey, head);
  const second = cell(latest, mkey, other);
  const ci = fmtCi(main, m.kind);
  return (
    <li className="hcard" aria-label={m.label}>
      <h3 className="t-label">{m.label}</h3>
      <p className="hcard__v tabular">
        <span className="sr-only">{main ? `${labelOf(head)}: ` : `${labelOf(head)}: not measured`}</span>
        {fmt(main, m.kind)}
      </p>
      <p className="hcard__ci">{main ? (ci ?? 'interval not exported') : noRun.short}</p>
      <p className="hcard__cloud">
        <span>{labelOf(other)}</span> <b className="tabular">{fmt(second, m.kind)}</b>
      </p>
      <p className="hcard__what">{headlineCards[mkey]?.what}</p>
    </li>
  );
}

/** Rows of a results table (providers, repro, dev grid) in the exported column order, then the file's notes. */
function RowsTable({ title, res, empty }: { title: string; res: { status: string; data?: ResultsTable; error?: { code: string } }; empty: string }) {
  const rows = res.data?.rows ?? [];
  const cols = res.data?.columns?.length ? res.data.columns : rows.length ? Object.keys(rows[0] ?? {}) : [];
  const notes = res.data?.notes ?? [];
  return (
    <div className="rows">
      <h3 className="t-label">{title}</h3>
      {res.status === 'loading' ? (
        <Skeleton lines={2} label={`Loading ${title}`} />
      ) : rows.length === 0 ? (
        <p className="rows__empty">{empty}</p>
      ) : (
        <div className="table-scroll" role="region" aria-label={`${title} table`} tabIndex={0}>
          <table className="plain">
            <thead>
              <tr>
                {cols.map((c) => (
                  <th key={c} scope="col">
                    {c.replace(/_/g, ' ')}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {cols.map((c) => (
                    <td key={c} className="mono">
                      {cellText(r[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {res.status !== 'loading' &&
        notes.map((n) => (
          <p className="proof__note" key={n}>
            {n}
          </p>
        ))}
    </div>
  );
}

/** What a table shows when its file does not load: nothing, never a number. */
const NO_TABLE: ResultsTable = { placeholder: true, columns: [], rows: [], notes: [] };

/** Proof (route `/proof`): headline measures, both providers, per type, the redistributable slice, run record, links. */
export default function ProofView() {
  useTitle('Proof');
  const source = useSource();
  const res = useResource('latest', (s) => source.resultsLatest(s));
  const providers = useResource('results-providers', (s) => source.resultsTable('providers', s).catch((): ResultsTable => NO_TABLE));
  const repro = useResource('results-repro', (s) => source.resultsTable('repro', s).catch((): ResultsTable => NO_TABLE));
  const devArms = useResource('results-dev-arms', (s) => source.resultsTable('dev_arms', s).catch((): ResultsTable => NO_TABLE));
  const latest = res.status === 'ready' ? res.data : null;
  const missing = res.status === 'error' && res.error.code === 'snapshot_missing';
  const measured = latest !== null && !latest.placeholder;
  const shown = res.status === 'ready' || missing;
  const unmeasured = measured ? providersColumns.filter((p) => !latest.metrics.some((m) => m.by_provider[p.key])) : [];
  const sliceMeasured = sliceMeasures.some((k) => providersColumns.some((p) => cell(latest, sliceKey(k), p.key)));

  return (
    <div className="wrap proof">
      <header className="view-head">
        <h1 className="t-h2">
          {proofHead.title.lead} <em>{proofHead.title.em}</em>
        </h1>
        <p className="t-body">{proofHead.intro}</p>
        {!measured && shown && (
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
          <div>
            <dt>{proofHead.headline}</dt>
            <dd>{measured ? `${labelOf(headlineKey(latest))} (${headlineKey(latest)})` : '—'}</dd>
          </div>
        </dl>
      </header>

      {res.status === 'loading' && <Skeleton lines={6} label="Loading results" />}
      {res.status === 'error' && !missing && <ErrorState title="The results file did not load" message={res.error.message} code={res.error.code} requestId={res.error.requestId ?? undefined} onRetry={res.reload} />}

      {shown && (
        <>
          {!measured && <ErrorState kind="pending" title={noRun.title} message={noRun.text} className="proof__empty" />}

          <section className="proof__sec" aria-labelledby="p-head">
            <h2 className="t-h3" id="p-head">
              {sections.headline}
            </h2>
            <ul className="hcards">
              {Object.keys(headlineCards).map((k) => (
                <HeadlineCard key={k} latest={latest} mkey={k} />
              ))}
            </ul>
            {unmeasured.map((p) => (
              <p className="proof__note" key={p.key}>
                {noProviderRun(p.label)}
              </p>
            ))}
            <p className="proof__note">{targetsNote}</p>
          </section>

          <section className="proof__sec" aria-labelledby="p-all">
            <h2 className="t-h3" id="p-all">
              {sections.all}
            </h2>
            <div className="table-scroll" role="region" aria-label={`${sections.all} table`} tabIndex={0}>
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
                      Interval ({labelOf(headlineKey(latest))})
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {measures.map((m) => (
                    <tr key={m.key}>
                      <th scope="row">{m.label}</th>
                      {providersColumns.map((p) => (
                        <td key={p.key} className="v tabular">
                          {fmt(cell(latest, m.key, p.key), m.kind)}
                        </td>
                      ))}
                      <td className="ci">
                        <Whisker v={cell(latest, m.key, headlineKey(latest))} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="proof__sec" aria-labelledby="p-types">
            <h2 className="t-h3" id="p-types">
              {sections.types}
            </h2>
            <p className="proof__note">{sections.typesIntro}</p>
            <div className="table-scroll" role="region" aria-label={`${sections.types} table`} tabIndex={0}>
              <table className="plain">
                <thead>
                  <tr>
                    <th scope="col">Type</th>
                    {typeMeasures.map((m) => (
                      <th scope="col" key={m.key} colSpan={2}>
                        {m.label}
                      </th>
                    ))}
                  </tr>
                  <tr className="sub">
                    <td />
                    {typeMeasures.flatMap((m) => providersColumns.map((p) => <th scope="col" key={`${m.key}${p.key}`}>{p.label}</th>))}
                  </tr>
                </thead>
                <tbody>
                  {questionTypes.map((t) => (
                    <tr key={t.key}>
                      <th scope="row">{t.label}</th>
                      {typeMeasures.flatMap((m) =>
                        providersColumns.map((p) => (
                          <td key={`${m.key}${p.key}`} className="tabular mono">
                            {fmt(cell(latest, typeKey(t.key, m.key), p.key), m.kind)}
                          </td>
                        )),
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="proof__sec" aria-labelledby="p-slice">
            <h2 className="t-h3" id="p-slice">
              {sections.slice}
            </h2>
            <p className="proof__note">{sections.sliceIntro}</p>
            {measured && !sliceMeasured && <p className="proof__note">{noSliceRun}</p>}
            <div className="table-scroll" role="region" aria-label={`${sections.slice} table`} tabIndex={0}>
              <table className="plain">
                <thead>
                  <tr>
                    <th scope="col">Measure</th>
                    {providersColumns.map((p) => (
                      <th scope="col" key={p.key}>
                        {p.label}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {sliceMeasures.map((k) => {
                    const m = measures.find((x) => x.key === k);
                    return m ? (
                      <tr key={k}>
                        <th scope="row">{m.label}</th>
                        {providersColumns.map((p) => (
                          <td key={p.key} className="tabular mono">
                            {fmt(cell(latest, sliceKey(k), p.key), m.kind)}
                          </td>
                        ))}
                      </tr>
                    ) : null;
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="proof__sec" aria-labelledby="p-run">
            <h2 className="t-h3" id="p-run">
              {sections.run}
            </h2>
            <p className="proof__note">{sections.runIntro}</p>
            <dl className="hashline hashline--run">
              <div>
                <dt>run id</dt>
                <dd>{latest?.run_id ?? '—'}</dd>
              </div>
              <div>
                <dt>recorded</dt>
                <dd>{latest?.created_at ?? '—'}</dd>
              </div>
            </dl>
            <RowsTable title={tables.providers} res={providers} empty={noRun.short} />
            <RowsTable title={tables.repro} res={repro} empty={noRun.short} />
            <RowsTable title={tables.devArms} res={devArms} empty={noRun.short} />
          </section>
        </>
      )}

      <section className="proof__sec" aria-labelledby="p-pre">
        <h2 className="t-h3" id="p-pre">
          {sections.prereg}
        </h2>
        <p className="proof__note">{sections.preregIntro}</p>
        <ul className="proof__links">
          {preregLinks.map((l) => (
            <li key={l.href}>
              <a href={l.href} rel="noreferrer noopener">
                {l.label}
              </a>
            </li>
          ))}
        </ul>
        <p className="proof__note">{preregNote}</p>
      </section>
    </div>
  );
}
