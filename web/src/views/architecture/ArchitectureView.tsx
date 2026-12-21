import { useEffect, useState } from 'react';
import { useLocation } from 'react-router';
import { SegmentedToggle } from '../../design/primitives';
import { archHead, encryption, limits, neverLeaves, nodes, outside, pipelines, wire } from '../../content/architecture';
import { useTitle } from '../../app/useTitle';
import { useSource } from '../../app/source-context';
import { useResource } from '../../api/useResource';
import { PipelineDiagram } from './PipelineDiagram';
import type { Mode } from './layout';
import { providerOptions } from './providers';
import './architecture.css';

/**
 * Architecture (route `/architecture`): the trust boundary with the Local/Cloud switch, the two pipelines as an
 * interactive diagram, the key chain with the schema's encrypted columns, and the honest limits of that design.
 */
export default function ArchitectureView() {
  useTitle('Architecture');
  const source = useSource();
  const prov = useResource('providers', (s) => source.providers(s));
  const list = prov.status === 'ready' ? prov.data : [];
  const [mode, setMode] = useState<Mode>('ollama');
  const w = mode === 'ollama' ? wire.local : wire.cloud;
  const { hash } = useLocation();

  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView();
  }, [hash]);

  return (
    <div className="arch-view" data-provider={mode}>
      <div className="wrap">
        <div className="view-head view-head__row">
          <div>
            <h1 className="t-h2">
              {archHead.title.lead} <em>{archHead.title.em}</em>
            </h1>
            <p className="t-body">{archHead.intro}</p>
          </div>
          <SegmentedToggle
            className="arch-toggle"
            label={archHead.toggle}
            value={mode}
            onChange={setMode}
            options={providerOptions(list)}
            hint={list.length === 0 ? archHead.providersPending : undefined}
          />
        </div>
        <div className="arch">
          <div className="machine" aria-label={archHead.machine} role="group">
            <span className="machine__label" aria-hidden="true">
              {archHead.machine}
            </span>
            {nodes.map((n) => (
              <div key={n.id} className={['node', 'encrypted' in n && n.encrypted ? 'node--enc' : '', 'llm' in n && n.llm ? 'node--llm' : ''].join(' ')}>
                <b>{n.title}</b>
                {n.text}
                <code>{n.code}</code>
              </div>
            ))}
            <div className="node node--wide">
              <b>{neverLeaves.title}</b>
              {neverLeaves.items.map((i) => (
                <span key={i}>{i}</span>
              ))}
            </div>
          </div>
          <div className="wire" aria-live="polite">
            <p>
              <b>{w.title}</b>
              {w.text}
            </p>
          </div>
          <div className="outside">
            <b>{outside.title}</b>
            {mode === 'ollama' ? outside.local : outside.cloud}
          </div>
        </div>
      </div>

      <section className="sec" aria-labelledby="pipes-h">
        <div className="wrap">
          <div className="sec-head">
            <h2 className="t-h2" id="pipes-h">
              {pipelines.title.lead} <em>{pipelines.title.em}</em>
            </h2>
            <p className="t-body">{pipelines.intro}</p>
          </div>
          <PipelineDiagram mode={mode} />
        </div>
      </section>

      <section className="sec" id="encryption" aria-labelledby="enc-h">
        <div className="wrap">
          <div className="sec-head">
            <h2 className="t-h2" id="enc-h">
              {encryption.title.lead} <em>{encryption.title.em}</em>
            </h2>
            <p className="t-body">{encryption.intro}</p>
          </div>
          <ol className="chain">
            {encryption.chain.map((c) => (
              <li key={c.title} className="chain__k">
                <b>{c.title}</b>
                {c.text}
                <code>{c.code}</code>
              </li>
            ))}
          </ol>
          <div className="enc-grid">
            <div>
              <h3 className="enc-h">{encryption.deleteTitle}</h3>
              <ol className="del">
                {encryption.deleteSteps.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
              <div className="arch-foot">
                {encryption.whys.map((x) => (
                  <p key={x.title}>
                    <b>{x.title}</b>
                    {x.text}
                  </p>
                ))}
              </div>
            </div>
            <div>
              <h3 className="enc-h">{encryption.schemaTitle}</h3>
              <table className="schema">
                <caption>{encryption.schemaNote}</caption>
                <thead>
                  <tr>
                    <th scope="col">table</th>
                    <th scope="col">columns</th>
                  </tr>
                </thead>
                <tbody>
                  {encryption.schema.map((t) => (
                    <tr key={t.table}>
                      <th scope="row">{t.table}</th>
                      <td>
                        {t.cols.map((c) =>
                          t.enc.includes(c) ? (
                            <span key={c} className="col col--enc">
                              {c}
                              <small> enc</small>
                            </span>
                          ) : (
                            <span key={c} className="col">
                              {c}
                            </span>
                          ),
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <section className="sec" id="limits" aria-labelledby="limits-h">
        <div className="wrap">
          <div className="sec-head">
            <h2 className="t-h2" id="limits-h">
              {limits.title.lead} <em>{limits.title.em}</em>
            </h2>
            <p className="t-body">{limits.intro}</p>
          </div>
          <table className="limits">
            <thead>
              <tr>
                <th scope="col">{limits.protectedLabel}</th>
                <th scope="col">{limits.notLabel}</th>
              </tr>
            </thead>
            <tbody>
              {limits.rows.map((r) => (
                <tr key={r.no}>
                  <td>{r.yes}</td>
                  <td>{r.no}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
