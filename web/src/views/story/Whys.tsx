import { Link } from 'react-router';
import { MarginNumber } from '../../design/primitives';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { whys, whysSection } from '../../content/story';
import { measured, runFacts } from './metrics';

/**
 * The nine whys, set like a commentary's argument: margin number, proposition, and in the margin the proof, the
 * place where it is checked, and the measured values (read from results/latest.json; "—" until a run exists).
 */
export function Whys() {
  const source = useSource();
  const res = useResource('latest', (s) => source.resultsLatest(s));
  const latest = res.status === 'ready' ? res.data : null;
  const facts = runFacts(latest);

  return (
    <div className="whys">
      {whys.map((w, i) => (
        <article className="why" key={w.question} aria-labelledby={`why-${i}`}>
          <MarginNumber n={i + 1} />
          <div>
            <h3 id={`why-${i}`}>{w.question}</h3>
            <p className="why__ans">
              {w.answer}
              <sup className="fn-sup" aria-hidden="true">
                {i + 2}
              </sup>
            </p>
          </div>
          <aside aria-label={`Proof for: ${w.question}`}>
            <span className="fn-sup why__n" aria-hidden="true">
              {i + 2}
            </span>
            <div>
              <b>Proof</b>
              <span className="why__proof">{w.proof}</span>
              {w.metrics && (
                <dl className="why__m">
                  {w.metrics.map((m) => (
                    <div key={m.key}>
                      <dt>{m.label}</dt>
                      <dd className="tabular">
                        {whysSection.local} {measured(latest, m.key, 'ollama', m.kind)} · {whysSection.cloud} {measured(latest, m.key, 'nvidia', m.kind)}
                      </dd>
                    </div>
                  ))}
                </dl>
              )}
              {w.runFacts && (
                <dl className="why__m">
                  <div>
                    <dt>{whysSection.runs}</dt>
                    <dd className="tabular">{facts.runs}</dd>
                  </div>
                  <div>
                    <dt>{whysSection.lock}</dt>
                    <dd className="tabular">{facts.lock}</dd>
                  </div>
                </dl>
              )}
              <Link className="why__link" to={w.link.to}>
                {w.link.label}
                <span aria-hidden="true"> →</span>
              </Link>
            </div>
          </aside>
        </article>
      ))}
      <p className="whys__note">{whysSection.pending}</p>
    </div>
  );
}
