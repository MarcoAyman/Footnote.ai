import { useRef, type CSSProperties } from 'react';
import { Stamp } from '../../design/primitives';
import { QUOTE_573C_1_1, arms, page178, refusal, reply, steps, storySection, trail, triage, type StepId } from '../../content/story';
import { Sheet } from './Sheet';
import { useSheetFrame } from './useSheetFrame';

const idx = (i: number) => ({ '--i': i }) as CSSProperties;

/** The reply JSON, one line per span so the motion can write it line by line. */
const REPLY_LINES: Array<Array<[string, string?]>> = [
  [['{']],
  [['  '], ['"claims"', 'k'], [': [{']],
  [['    '], ['"source"', 'k'], [': '], ['"S1"', 's1'], [',']],
  [['    '], ['"quote"', 'k'], [': '], [`"${QUOTE_573C_1_1}"`, 'v']],
  [['  }, … ]']],
  [['}']],
];

export interface StageProps {
  /** 1-based active step. */
  step: number;
  /** Highest step reached so far (the stamp lands once). */
  reached: number;
}

/**
 * The sticky stage: BGB page 178 on its sheet, with the overlays each step switches on, and three plates (search,
 * reply, refusal) that cover the sheet for the query-time steps. CSS reads `data-step` / `data-past`; the scroll
 * motion only drives CSS variables on this element, so without motion every overlay sits in its end state.
 */
export function Stage({ step, reached }: StageProps) {
  const win = useRef<HTMLDivElement>(null);
  const sheet = useRef<HTMLDivElement>(null);
  const current = steps[Math.min(Math.max(step, 1), steps.length) - 1] as (typeof steps)[number];
  const id: StepId = current.id;
  const frame = useSheetFrame(id, win, sheet);
  const past = steps
    .slice(0, step)
    .map((s) => s.id)
    .join(' ');

  return (
    <figure className="stage" data-step={id} data-past={past} aria-label={storySection.stageLabel}>
      <div className="crumb">
        <span>{current.crumb[0]}</span>
        <b>{current.crumb[1]}</b>
      </div>
      <div className="window" ref={win}>
        {/* the page */}
        <div className="plate plate--sheet">
          <div className="sheet-move" ref={sheet} style={{ transform: `translate3d(${frame.tx}px, ${frame.ty}px, 0) scale(${frame.s})` }}>
            <Sheet blocks={page178} />
          </div>
          <div className="scan" aria-hidden="true">
            <span />
          </div>
          <div className="lanes" aria-hidden="true">
            <span className="lanes__t">{triage.title}</span>
            {triage.lanes.map((l) => (
              <span key={l.id} className={l.id === triage.chosen ? 'lane lane--on' : 'lane'}>
                <b>{l.id}</b>
                <small>{l.text}</small>
                <i />
              </span>
            ))}
          </div>
          <ol className="tree" aria-hidden="true">
            {trail.map((t, i) => (
              <li key={t} style={idx(i)}>
                {t}
              </li>
            ))}
          </ol>
        </div>

        {/* Q3–Q4: three arms converge */}
        <div className="plate plate--arms">
          <p className="plate__q" lang="de">
            „{storySection.question.de}“
          </p>
          <div className="arms">
            <ul className="arms__list">
              {arms.list.map((a) => (
                <li key={a.id} className={a.silent ? 'arm arm--silent' : 'arm'}>
                  <b>{a.name}</b>
                  <span>{a.how}</span>
                  <i lang="de">{a.sees}</i>
                </li>
              ))}
            </ul>
            <svg className="arms__wires" viewBox="0 0 100 300" preserveAspectRatio="none" aria-hidden="true" focusable="false">
              <defs>
                <clipPath id="arms-reach">
                  <rect className="arms__reach" x="0" y="0" width="100" height="300" />
                </clipPath>
              </defs>
              <g clipPath="url(#arms-reach)">
                <path className="w w--silent" d="M0 50 C 52 50, 48 150, 100 150" vectorEffect="non-scaling-stroke" />
                <path className="w" d="M0 150 H 100" vectorEffect="non-scaling-stroke" />
                <path className="w" d="M0 250 C 52 250, 48 150, 100 150" vectorEffect="non-scaling-stroke" />
              </g>
            </svg>
            <div className="arms__right">
              <div className="fuse">
                <b>{arms.fuse.name}</b>
                <span>{arms.fuse.how}</span>
              </div>
              <div className="arms__out">
                <span className="arms__s1">{arms.out.label}</span>
                <span>
                  {arms.out.anchor} · {arms.out.page}
                </span>
                <small>{arms.out.found}</small>
              </div>
              <p className="arms__grade">{arms.grade}</p>
            </div>
          </div>
        </div>

        {/* Q5–Q7: context in, JSON out */}
        <div className="plate plate--reply">
          <div className="ctx">
            <span className="plate__label">{reply.contextLabel}</span>
            <b>{reply.contextTrail}</b>
            <p lang="de">{reply.contextText}</p>
          </div>
          <p className="to-model">
            <span aria-hidden="true">↓</span> {reply.model}
          </p>
          <div className="rep">
            <span className="plate__label">{reply.replyLabel}</span>
            <pre lang="de">
              {REPLY_LINES.map((line, i) => (
                <span key={i} className="ln" style={idx(i)}>
                  {line.map(([t, k], j) => (k ? <span key={j} className={`j-${k}`}>{t}</span> : t))}
                </span>
              ))}
            </pre>
          </div>
        </div>

        {/* Q2 → Q9: refused by code */}
        <div className="plate plate--refuse">
          <p className="plate__q plate__q--big" lang="de">
            {refusal.question}
          </p>
          <Stamp reason={refusal.stampReason} animate={reached >= 8} />
          <ol className="halt">
            {refusal.halt.map((h, i) => (
              <li key={h.code} className={`halt--${h.state}`} style={idx(i)}>
                <span className="halt__c">{h.code}</span>
                <b>{h.name}</b>
                <span>{h.text}</span>
              </li>
            ))}
          </ol>
        </div>
      </div>
    </figure>
  );
}
