import { useEffect, useMemo, useState } from 'react';
import { Chip, ErrorState, Skeleton } from '../../design/primitives';
import { atlas as atlasCopy, atlasText, columns, corpusHead, empty, filters as fcopy, licenceText, type ColumnKey } from '../../content/corpus';
import type { AtlasQueries, LibraryDocument } from '../../api/schemas';
import type { Source } from '../../api/source';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { useTheme } from '../../app/theme';
import { useTitle } from '../../app/useTitle';
import { AtlasCanvas } from './AtlasCanvas';
import { AtlasFormatError, decodeAtlas, type AtlasFamily, type AtlasMeta, type DecodedAtlas } from '../../api/atlas-decode';
import { filterDocs, isRedistributable, noFilters, sortDocs, type TableFilters } from './library-table';
import { familyColour, familyShape, type Shape } from './palette';
import './corpus.css';

interface Fixture {
  buffer: ArrayBuffer;
  meta: AtlasMeta;
  queries: AtlasQueries;
  library: LibraryDocument[];
}

/** `?fixture=1` in the dev server only: a labelled synthetic atlas and library. The import is dropped from builds. */
function useDevFixture(): Fixture | null {
  const [fx, setFx] = useState<Fixture | null>(null);
  useEffect(() => {
    if (!import.meta.env.DEV || new URLSearchParams(location.search).get('fixture') !== '1') return;
    void import('./dev-fixture').then((m) => {
      const a = m.fixtureAtlas();
      setFx({ buffer: a.buffer, meta: a.meta, queries: m.fixtureQueries(), library: m.fixtureLibrary() });
    });
  }, []);
  return fx;
}

/** Marker swatch in the legend: the same shape the canvas uses, so colour is never the only cue. */
function Swatch({ shape, colour }: { shape: Shape; colour: string }) {
  const d = { circle: 'M7 2a5 5 0 1 0 .01 0z', square: 'M2 2h10v10H2z', triangle: 'M7 1.5l5.5 10h-11z', diamond: 'M7 1l6 6-6 6-6-6z' }[shape];
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" focusable="false">
      <path d={d} fill={colour} />
    </svg>
  );
}

/** The sidecar atlas.json through the source; null when absent or malformed (family names fall back to "Family N"). */
async function loadMeta(source: Source, signal: AbortSignal): Promise<AtlasMeta | null> {
  try {
    return await source.atlasMeta(signal);
  } catch {
    return null;
  }
}

/** Corpus (route `/corpus`): the 2-D Paragraph Atlas and the searchable, sortable document table. */
export default function CorpusView() {
  useTitle('Corpus');
  const source = useSource();
  const { theme } = useTheme();
  const fixture = useDevFixture();
  const lib = useResource('library', (s) => source.library(s));
  const bin = useResource('atlas', async (s) => {
    try {
      return decodeAtlas(await source.atlas(s));
    } catch (e) {
      if (e instanceof AtlasFormatError && e.kind === 'empty') return null;
      throw e;
    }
  });
  const side = useResource('atlas-meta', (s) => loadMeta(source, s));
  const qres = useResource('atlas-queries', (s) => source.atlasQueries(s));

  const decoded: DecodedAtlas | null = useMemo(() => (fixture ? decodeAtlas(fixture.buffer) : bin.status === 'ready' ? bin.data : null), [fixture, bin]);
  const meta = fixture ? fixture.meta : side.status === 'ready' ? side.data : null;
  const queries = useMemo(() => (fixture ? fixture.queries : qres.status === 'ready' ? qres.data : null)?.queries ?? [], [fixture, qres]);
  const docs = useMemo(() => (fixture ? fixture.library : lib.status === 'ready' ? lib.data : []), [fixture, lib]);

  const families: AtlasFamily[] = useMemo(() => {
    const n = decoded?.familyCount ?? 0;
    const names = new Map((meta?.families ?? []).map((f) => [f.id, f.name]));
    return Array.from({ length: n }, (_, id) => ({ id, name: names.get(id) ?? `Family ${id + 1}` }));
  }, [decoded, meta]);
  const counts = useMemo(() => {
    const c = new Array<number>(families.length).fill(0);
    if (decoded) for (let i = 0; i < decoded.count; i++) c[decoded.family[i] ?? 0] = (c[decoded.family[i] ?? 0] ?? 0) + 1;
    return c;
  }, [decoded, families.length]);

  const [hidden, setHidden] = useState<ReadonlySet<number>>(new Set());
  const toggleFamily = (f: number) =>
    setHidden((h) => {
      const next = new Set(h);
      if (!next.delete(f)) next.add(f);
      return next;
    });

  // ---- table state
  const [flt, setFlt] = useState<TableFilters>(noFilters);
  const [sort, setSort] = useState<{ col: ColumnKey; dir: 'asc' | 'desc' }>({ col: 'title', dir: 'asc' });
  const rows = useMemo(() => sortDocs(filterDocs(docs, flt), sort.col, sort.dir), [docs, flt, sort]);
  const familyOptions = useMemo(() => [...new Set(docs.map((d) => d.family))].sort((a, b) => a.localeCompare(b, 'de')), [docs]);
  const licenceOptions = useMemo(() => [...new Set(docs.map((d) => d.licence))].sort((a, b) => a.localeCompare(b, 'de')), [docs]);
  const filtered = flt.query !== '' || flt.family !== '' || flt.licence !== '' || flt.slice !== 'all';

  const libMissing = lib.status === 'error' && lib.error.code === 'snapshot_missing';
  const noLibrary = !fixture && ((lib.status === 'ready' && docs.length === 0) || libMissing);
  const atlasLoading = !fixture && bin.status === 'loading';
  const atlasError = !fixture && bin.status === 'error' && bin.error.code !== 'snapshot_missing';
  const label = decoded ? atlasText.summary(decoded.count, families.length, queries.length) : `${atlasCopy.title}: ${atlasCopy.empty}`;

  return (
    <div className="wrap corpus">
      <header className="view-head">
        <h1 className="t-h2">
          {corpusHead.title.lead} <em>{corpusHead.title.em}</em>
        </h1>
        <p className="t-body">{corpusHead.intro}</p>
      </header>

      <section className="corpus__atlas" aria-labelledby="atlas-h">
        <div className="corpus__atlas-head">
          <h2 className="t-h3" id="atlas-h">
            {atlasCopy.title}
          </h2>
          {decoded ? (
            <Chip tone="archive">{`${decoded.count.toLocaleString('en')} leaves · ${families.length} families`}</Chip>
          ) : (
            <Chip tone="pending">{atlasCopy.pending}</Chip>
          )}
          {fixture && <Chip tone="warn">synthetic fixture</Chip>}
        </div>
        {fixture && <p className="corpus__fixture">{atlasCopy.fixtureLabel}</p>}
        {atlasError && bin.status === 'error' && (
          <ErrorState title="The atlas did not load" message={bin.error.message} code={bin.error.code} requestId={bin.error.requestId ?? undefined} onRetry={bin.reload} />
        )}
        <div className="atlas">
          <AtlasCanvas atlas={decoded} families={families} queries={queries.map((q) => ({ id: q.id, question: q.question, xy: q.xy }))} label={label} hidden={hidden} />
          {!decoded && <p className="atlas__empty">{atlasLoading ? atlasCopy.loading : atlasCopy.empty}</p>}
        </div>
        {decoded && (
          <ul className="atlas__legend" aria-label={atlasCopy.legend}>
            {families.map((f) => (
              <li key={f.id}>
                <button type="button" aria-pressed={!hidden.has(f.id)} onClick={() => toggleFamily(f.id)} className="legend__btn">
                  <Swatch shape={familyShape(f.id)} colour={familyColour(theme, f.id)} />
                  <span>{f.name}</span>
                  <span className="legend__n">{(counts[f.id] ?? 0).toLocaleString('en')}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        <p className="atlas__caption">{atlasCopy.caption}</p>

        {decoded && (
          <details className="atlas__twin">
            <summary>{atlasCopy.tableTwin}</summary>
            <table className="twin">
              <caption>Leaf points per family</caption>
              <thead>
                <tr>
                  <th scope="col">Family</th>
                  <th scope="col">Leaves</th>
                </tr>
              </thead>
              <tbody>
                {families.map((f) => (
                  <tr key={f.id}>
                    <th scope="row">{f.name}</th>
                    <td className="tabular">{(counts[f.id] ?? 0).toLocaleString('en')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <table className="twin">
              <caption>{atlasCopy.queries}</caption>
              <thead>
                <tr>
                  <th scope="col">#</th>
                  <th scope="col">Question</th>
                  <th scope="col">Position</th>
                </tr>
              </thead>
              <tbody>
                {queries.length === 0 ? (
                  <tr>
                    <td colSpan={3}>{atlasCopy.queriesNone}</td>
                  </tr>
                ) : (
                  queries.map((q, n) => (
                    <tr key={q.id}>
                      <th scope="row">{n + 1}</th>
                      <td>{q.question}</td>
                      <td className="tabular lib__mono">{`x ${q.xy[0].toFixed(2)}, y ${q.xy[1].toFixed(2)}`}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </details>
        )}
      </section>

      <section className="corpus__table" aria-labelledby="lib-h">
        <h2 className="t-h3" id="lib-h">
          Documents
        </h2>
        {!fixture && lib.status === 'loading' && <Skeleton lines={5} label="Loading the library" />}
        {!fixture && lib.status === 'error' && !libMissing && (
          <ErrorState title="The library did not load" message={lib.error.message} code={lib.error.code} requestId={lib.error.requestId ?? undefined} onRetry={lib.reload} />
        )}
        {(fixture || lib.status === 'ready' || libMissing) && (
          <>
            {!noLibrary && (
              <form className="lib__filters" role="search" aria-label="Filter documents" onSubmit={(e) => e.preventDefault()}>
                <label className="lib__field lib__field--grow">
                  <span>{fcopy.search}</span>
                  <input type="search" value={flt.query} placeholder={fcopy.searchHint} onChange={(e) => setFlt({ ...flt, query: e.target.value })} />
                </label>
                <label className="lib__field">
                  <span>{fcopy.family}</span>
                  <select value={flt.family} onChange={(e) => setFlt({ ...flt, family: e.target.value })}>
                    <option value="">{fcopy.allFamilies}</option>
                    {familyOptions.map((f) => (
                      <option key={f}>{f}</option>
                    ))}
                  </select>
                </label>
                <label className="lib__field">
                  <span>{fcopy.licence}</span>
                  <select value={flt.licence} onChange={(e) => setFlt({ ...flt, licence: e.target.value })}>
                    <option value="">{fcopy.allLicences}</option>
                    {licenceOptions.map((l) => (
                      <option key={l}>{l}</option>
                    ))}
                  </select>
                </label>
                <label className="lib__field">
                  <span>{columns[3].label}</span>
                  <select value={flt.slice} onChange={(e) => setFlt({ ...flt, slice: e.target.value as TableFilters['slice'] })}>
                    <option value="all">All</option>
                    <option value="redistributable">{fcopy.redistributable}</option>
                    <option value="fetch-only">{fcopy.fetchOnly}</option>
                  </select>
                </label>
                {filtered && (
                  <button type="button" className="lib__clear" onClick={() => setFlt(noFilters)}>
                    {fcopy.clear}
                  </button>
                )}
              </form>
            )}
            <p className="lib__count" role="status">
              {noLibrary ? '' : fcopy.count(rows.length, docs.length)}
            </p>
            <div className="table-scroll" role="region" aria-label="Library documents" tabIndex={0}>
              <table className="lib">
                <thead>
                  <tr>
                    {columns.map((c) => (
                      <th key={c.key} scope="col" aria-sort={sort.col === c.key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                        <button type="button" className="lib__sort" onClick={() => setSort((s) => ({ col: c.key, dir: s.col === c.key && s.dir === 'asc' ? 'desc' : 'asc' }))}>
                          {c.label}
                          <span aria-hidden="true">{sort.col === c.key ? (sort.dir === 'asc' ? ' ↑' : ' ↓') : ''}</span>
                        </button>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((d) => (
                    <tr key={d.id}>
                      <th scope="row">
                        <span className="lib__title">{d.title}</span>
                        <span className="lib__file">{d.file}</span>
                      </th>
                      <td>{d.family}</td>
                      <td>{d.licence}</td>
                      <td>
                        {isRedistributable(d) ? (
                          <Chip tone="verified">{d.redistributable === 'open-licence' ? licenceText.open : licenceText.yes}</Chip>
                        ) : d.redistributable == null ? (
                          <span className="lib__mono">{licenceText.unknown}</span>
                        ) : (
                          <>
                            <Chip tone="warn">{licenceText.no}</Chip>
                            {d.source_url && (
                              <a className="lib__src" href={d.source_url} rel="noreferrer noopener" title={licenceText.fetchNote}>
                                {licenceText.source}<span className="sr-only"> for {d.title}</span>
                              </a>
                            )}
                          </>
                        )}
                      </td>
                      <td className="tabular">{d.pages}</td>
                      <td className="lib__mono">
                        {Object.entries(d.lanes)
                          .map(([k, v]) => `${k} ${v}`)
                          .join(' · ') || '—'}
                      </td>
                      <td className="tabular lib__mono">{d.drift == null ? '—' : d.drift.toFixed(3)}</td>
                      <td>{d.searchable ? 'yes' : 'no'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {noLibrary && <ErrorState kind="pending" title={empty.title} message={empty.text} />}
              {!noLibrary && rows.length === 0 && <ErrorState kind="empty" title={fcopy.none} />}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
