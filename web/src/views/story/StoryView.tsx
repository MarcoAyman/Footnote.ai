import { useEffect, useRef, useState, type RefObject } from 'react';
import { ButtonLink, MarginNumber, footnoteLabel } from '../../design/primitives';
import { hero, preface, refusal, steps, storySection, tryIt, whysSection } from '../../content/story';
import { useTitle } from '../../app/useTitle';
import { Link } from 'react-router';
import { Stage } from './Stage';
import { Verifier } from './Verifier';
import { Whys } from './Whys';
import { boldParts } from './verify-text';
import { prefersReducedMotion, startStoryMotion } from './motion';
import './story.css';

/** `**phrase**` in the step copy → bold. */
function Rich({ text }: { text: string }) {
  return (
    <>
      {boldParts(text).map((p, i) => (i % 2 ? <b key={i}>{p}</b> : p))}
    </>
  );
}

/** Active step = the step whose text crosses the middle band of the viewport (as in the concept). */
function useActiveStep(list: RefObject<HTMLOListElement | null>) {
  const [step, setStep] = useState(1);
  const [reached, setReached] = useState(1);
  useEffect(() => {
    const el = list.current;
    if (!el || typeof IntersectionObserver === 'undefined') return;
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (!e.isIntersecting) continue;
          const n = Number((e.target as HTMLElement).dataset.n);
          setStep(n);
          setReached((r) => Math.max(r, n));
        }
      },
      // phones: the sticky stage covers the top third, so the reading band sits lower
      { rootMargin: window.matchMedia?.('(max-width: 900px)').matches ? '-64% 0px -34% 0px' : '-48% 0px -48% 0px' },
    );
    el.querySelectorAll('li[data-n]').forEach((li) => io.observe(li));
    return () => io.disconnect();
  }, [list]);
  return { step, reached };
}

/**
 * Story (route `/`): hero, the preliminary remark (why German law), one sentence followed through the pipeline on
 * the real BGB page 178 (a sticky stage driven by the scroll steps), the nine whys with their proofs, and the way in.
 * GSAP ScrollTrigger is imported lazily and never under reduced motion: then every step is drawn in its end state.
 */
export default function StoryView() {
  useTitle('');
  const a = hero.apparatus;
  const root = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLOListElement>(null);
  const { step, reached } = useActiveStep(list);

  useEffect(() => {
    const el = root.current;
    if (!el || prefersReducedMotion() || typeof IntersectionObserver === 'undefined') return;
    let stop: (() => void) | null = null;
    let live = true;
    startStoryMotion(el)
      .then((s) => (live ? (stop = s) : s()))
      .catch(() => undefined); // without motion every step already sits in its end state
    return () => {
      live = false;
      stop?.();
    };
  }, []);

  return (
    <div className="story" ref={root}>
      <div className="hero">
        <div className="wrap">
          <div className="hero-grid">
            <div>
              <h1 className="t-display">
                {hero.title.lead} <em>{hero.title.em}</em>
                <a href="#fn1" className="hero__fn" aria-label={footnoteLabel({ n: a.n, anchor: a.anchor, page: a.page, verified: true })}>
                  <sup>{a.n}</sup>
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
          <a className="hero__scroll" href="#story">
            {hero.scroll}
            <span aria-hidden="true"> ↓</span>
          </a>
        </div>
      </div>

      <section className="sec preface" aria-labelledby="preface-h">
        <div className="wrap">
          <p className="t-label preface__label">{preface.label}</p>
          <h2 className="t-h2" id="preface-h">
            {preface.title.lead} <em>{preface.title.em}</em>
          </h2>
          <ol className="preface__pts">
            {preface.points.map((p, i) => (
              <li className="preface__pt" key={p.title}>
                <span className="preface__n" aria-hidden="true">
                  {['I.', 'II.', 'III.'][i]}
                </span>
                <h3>{p.title}</h3>
                <p>{p.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="sec" id="story" aria-labelledby="story-h">
        <div className="wrap">
          <div className="sec-head">
            <h2 className="t-h2" id="story-h">
              {storySection.title.lead} <em>{storySection.title.em}</em>
            </h2>
            <p className="t-body">{storySection.intro}</p>
            <p className="story__q">
              <span className="t-label">{storySection.question.label}</span>
              <q lang="de">{storySection.question.de}</q>
              <span className="story__en">{storySection.question.en}</span>
            </p>
          </div>
          <div className="story-grid">
            <Stage step={step} reached={reached} />
            <ol className="steps" ref={list}>
              {steps.map((s, i) => (
                <li key={s.id} data-id={s.id} data-n={i + 1} className={i + 1 === step ? 'on' : undefined}>
                  <MarginNumber n={i + 1} />
                  <div>
                    <p className="step__code">{s.code}</p>
                    <h3 className="t-h3">{s.title}</h3>
                    <p className="step__text">
                      <Rich text={s.text} />
                    </p>
                    {s.id === 'verify' && <Verifier />}
                    {s.id === 'refuse' && (
                      <div className="kinds">
                        <h4>{refusal.kindsTitle}</h4>
                        <dl>
                          {refusal.kinds.map((k) => (
                            <div key={k.code}>
                              <dt>
                                {k.title}
                                <code>{k.code}</code>
                              </dt>
                              <dd>{k.text}</dd>
                            </div>
                          ))}
                        </dl>
                      </div>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          </div>
          <p className="story__note">{storySection.note}</p>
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
          <Whys />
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
          <div className="try__go">
            <ButtonLink to="/app" arrow>
              {tryIt.cta}
            </ButtonLink>
            {tryIt.more.map((m) => (
              <Link key={m.to} to={m.to} className="try__more">
                {m.label}
              </Link>
            ))}
          </div>
        </div>
      </section>
    </div>
  );
}
