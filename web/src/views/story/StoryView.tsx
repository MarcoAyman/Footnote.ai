import { ButtonLink, MarginNumber, Stamp } from '../../design/primitives';
import { hero, page178, refusal, steps, storySection, tryIt, whys, whysSection } from '../../content/story';
import { useTitle } from '../../app/useTitle';
import { Sheet } from './Sheet';
import './story.css';

/**
 * Story (route `/`). P5a shell: hero, the story stage with the real page 178, the nine whys, the refusal and the
 * way in. The scroll sequence (GSAP ScrollTrigger, triage lanes, arms, verifier) is the P5b story builder's.
 */
export default function StoryView() {
  useTitle('');
  const a = hero.apparatus;
  return (
    <>
      <div className="hero">
        <div className="wrap">
          <div className="hero-grid">
            <div>
              <h1 className="t-display">
                {hero.title.lead} <em>{hero.title.em}</em>
                <a href="#fn1" className="hero__fn" aria-label="Footnote 1">
                  <sup>1</sup>
                </a>
              </h1>
              <p className="t-lede hero__lede">
                {hero.lede.before}
                <b>{hero.lede.strong}</b>
                {hero.lede.after}
              </p>
            </div>
            <ul className="marginalia" aria-label="The three promises">
              {hero.marginalia.map((m, i) => (
                <li key={m.title}>
                  <MarginNumber n={i + 1} />
                  <b>{m.title}</b>
                  {m.text}
                </li>
              ))}
            </ul>
          </div>
          <div className="apparatus">
            <p id="fn1">
              <span className="fn-sup apparatus__n">{a.n}</span>
              <span>
                <q lang="de">{a.quote}</q>
                <span className="apparatus__src">
                  {a.anchor} · {a.file} · PDF page {a.page} of {a.pages} · <i>{a.verdict}</i>
                </span>
              </span>
            </p>
          </div>
        </div>
      </div>

      <section className="sec" id="story" aria-labelledby="story-h">
        <div className="wrap">
          <div className="sec-head">
            <h2 className="t-h2" id="story-h">
              {storySection.title.lead} <em>{storySection.title.em}</em>
            </h2>
            <p className="t-body">{storySection.intro}</p>
          </div>
          <div className="story-grid">
            <div className="stage" data-step="1">
              <div className="crumb">
                <span>{steps[0]?.crumb[0]}</span>
                <b>{steps[0]?.crumb[1]}</b>
              </div>
              <div className="window">
                <Sheet blocks={page178} />
              </div>
            </div>
            <ol className="steps">
              {steps.map((s, i) => (
                <li key={s.title} className={i === 0 ? 'on' : undefined}>
                  <MarginNumber n={i + 1} />
                  <div>
                    <h3 className="t-h3">{s.title}</h3>
                    <p>{s.text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </div>
      </section>

      <section className="sec" id="why" aria-labelledby="why-h">
        <div className="wrap">
          <div className="sec-head">
            <h2 className="t-h2" id="why-h">
              {whysSection.title.lead} <em>{whysSection.title.em}</em>
            </h2>
            <p className="t-body">{whysSection.intro}</p>
          </div>
          <div className="whys">
            {whys.map((w, i) => (
              <article className="why" key={w.question}>
                <MarginNumber n={i + 1} />
                <div>
                  <h3>{w.question}</h3>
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
                  <span>
                    <b>Proof</b>
                    {w.proof}
                  </span>
                </aside>
              </article>
            ))}
          </div>
        </div>
      </section>

      <section className="sec" id="refusal" aria-labelledby="refusal-h">
        <div className="wrap ref-grid">
          <div className="sec-head">
            <h2 className="t-h2" id="refusal-h">
              {refusal.title.lead} <em>{refusal.title.em}</em>
            </h2>
            <p className="t-body">{refusal.reason}</p>
          </div>
          <div className="refused">
            <MarginNumber n={4} />
            <p className="refused__q" lang="de">
              {refusal.question}
            </p>
            <Stamp reason={refusal.stampReason} />
          </div>
        </div>
      </section>

      <section className="sec try" aria-labelledby="try-h">
        <div className="wrap try__row">
          <div>
            <h2 className="t-h2" id="try-h">
              {tryIt.title}
            </h2>
            <p className="t-body">{tryIt.text}</p>
          </div>
          <ButtonLink to="/app" arrow>
            {tryIt.cta}
          </ButtonLink>
        </div>
      </section>
    </>
  );
}
