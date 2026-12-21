import { QUOTE_573C_1_1, verifier } from '../../content/story';
import { firstMismatch, wordAt } from './verify-text';

const CHARS = [...QUOTE_573C_1_1];

/**
 * The verifier on the real quote: one span per character, all identical (the end state). The scroll motion counts
 * them up; under reduced motion this is what stays. The visual count is hidden from screen readers, which get the
 * whole sentence and the verdict once.
 */
export function Verifier() {
  const total = CHARS.length;
  const miss = firstMismatch(QUOTE_573C_1_1, verifier.counter.quote);
  const [before, word, after] = wordAt(verifier.counter.quote, miss);
  return (
    <div className="verify-wrap">
      <dl className="verify is-done">
        <dt>{verifier.wrote}</dt>
        <dd className="vq t-de" lang="de">
          <span aria-hidden="true">
            „
            {CHARS.map((c, i) => (
              <span key={i} className="c ok">
                {c}
              </span>
            ))}
            “
          </span>
          <span className="sr-only">„{QUOTE_573C_1_1}“</span>
        </dd>
        <dd className="vcount">
          <span aria-hidden="true">
            <b className="vnum tabular">{total}</b> / {total} {verifier.compared}
          </span>
          <span className="verdict">{verifier.verdict}</span>
          <span className="sr-only">
            {total} of {total} {verifier.compared}.
          </span>
        </dd>
      </dl>
      <div className="counter">
        <p className="counter__label">{verifier.counter.label}</p>
        <p className="counter__q t-de" lang="de">
          „{before}
          <mark className="miss">{word}</mark>
          {after}“
        </p>
        <p className="counter__v">
          character {miss + 1}: <i lang="de">{QUOTE_573C_1_1.slice(miss, miss + 1)}</i> ≠ <i lang="de">{verifier.counter.quote.slice(miss, miss + 1)}</i> · {verifier.counter.verdict}
        </p>
      </div>
    </div>
  );
}
