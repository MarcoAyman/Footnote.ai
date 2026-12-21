import { Chip, ErrorState, Skeleton } from '../../design/primitives';
import { atlas, columns, corpusHead, empty } from '../../content/corpus';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { useTitle } from '../../app/useTitle';
import { AtlasCanvas } from './AtlasCanvas';
import './corpus.css';

/** Corpus (route `/corpus`). P5a shell: the library table (library.json / GET /library) and the 2-D atlas frame. */
export default function CorpusView() {
  useTitle('Corpus');
  const source = useSource();
  const lib = useResource('library', (s) => source.library(s));
  const docs = lib.status === 'ready' ? lib.data : [];
  const notYet = (lib.status === 'ready' && docs.length === 0) || (lib.status === 'error' && lib.error.code === 'snapshot_missing');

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
            {atlas.title}
          </h2>
          <Chip tone="pending">not exported yet</Chip>
        </div>
        <div className="atlas">
          <AtlasCanvas points={[]} label={`${atlas.title}: ${atlas.empty}`} />
          <p className="atlas__empty">{atlas.empty}</p>
        </div>
        <p className="atlas__caption">{atlas.caption}</p>
      </section>

      <section className="corpus__table" aria-labelledby="lib-h">
        <h2 className="t-h3" id="lib-h">
          Documents
        </h2>
        {lib.status === 'loading' && <Skeleton lines={5} label="Loading the library" />}
        {lib.status === 'error' && !notYet && <ErrorState title="The library did not load" message={lib.error.message} code={lib.error.code} requestId={lib.error.requestId ?? undefined} onRetry={lib.reload} />}
        {(lib.status === 'ready' || notYet) && (
          <div className="table-scroll" role="region" aria-label="Library documents" tabIndex={0}>
            <table className="lib">
              <thead>
                <tr>
                  {columns.map((c) => (
                    <th key={c} scope="col">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id}>
                    <th scope="row">
                      <span className="lib__title">{d.title}</span>
                      <span className="lib__file">{d.file}</span>
                    </th>
                    <td>{d.family}</td>
                    <td>{d.fetch_only ? `${d.licence} · fetch-only` : d.licence}</td>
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
            {notYet && <ErrorState kind="pending" title={empty.title} message={empty.text} />}
          </div>
        )}
      </section>
    </div>
  );
}
