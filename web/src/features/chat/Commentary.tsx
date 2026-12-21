import type { Citation, Turn } from '../../api/schemas';
import { ErrorState, FootnoteMark, FootnoteNote, MarginNumber, Skeleton, Stamp } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';
import { germanQuote, parseAnswer, printedFootnotes } from './answer-model';

export interface ActiveFootnote {
  turnId: string;
  n: number;
}

export interface CommentaryProps {
  turns: Turn[];
  active: ActiveFootnote | null;
  selectedTurn: string | null;
  onFootnote: (turnId: string, n: number) => void;
  onSelectTurn: (turnId: string) => void;
}

/** A mark in the running text: a footnote button when verified, struck (never a footnote) when not. */
function Mark({ turn, n, cite, active, onFootnote }: { turn: Turn; n: number; cite: Citation | undefined; active: boolean; onFootnote: CommentaryProps['onFootnote'] }) {
  if (!cite?.verified) {
    return (
      <s className="ws-struck" title={copy.struck}>
        {n}
        <span className="sr-only"> ({copy.struck})</span>
      </s>
    );
  }
  return <FootnoteMark cite={cite} active={active} onActivate={() => onFootnote(turn.id, n)} />;
}

/** One turn as a commentary passage: margin number, the question in sans, the answer in serif with footnotes. */
function Passage({ turn, active, selected, onFootnote, onSelectTurn }: { turn: Turn; active: ActiveFootnote | null; selected: boolean } & Pick<CommentaryProps, 'onFootnote' | 'onSelectTurn'>) {
  const byN = new Map(turn.citations.map((c) => [c.n, c]));
  const paras = turn.status === 'refused' ? [] : parseAnswer(turn.answer, turn.citations);
  const notes = printedFootnotes(turn.citations);
  const isActive = (n: number) => active?.turnId === turn.id && active.n === n;
  return (
    <article className="ws-turn" id={`turn-${turn.id}`} aria-labelledby={`q-${turn.id}`} data-status={turn.status}>
      <button type="button" className="ws-turn__rn" aria-pressed={selected} onClick={() => onSelectTurn(turn.id)}>
        <MarginNumber n={turn.seq} />
        <span className="sr-only">{copy.turnSelect}</span>
      </button>
      <p className="ws-ask" id={`q-${turn.id}`}>
        {turn.question}
      </p>
      {turn.status === 'running' && (
        <div role="status" className="ws-running">
          <p>{copy.turnRunning(turn.stage)}</p>
          <Skeleton lines={2} label={copy.turnRunning(turn.stage)} />
        </div>
      )}
      {turn.status === 'failed' && <ErrorState title={copy.turnFailed} message={turn.error?.message} code={turn.error?.code} />}
      {turn.status === 'refused' && (
        <>
          <Stamp reason={turn.refusal_reason ? copy.refusal[turn.refusal_reason] : undefined} animate />
          {turn.answer && <p className="ws-c">{turn.answer}</p>}
        </>
      )}
      {paras.map((p, i) => (
        <div key={i}>
          <p className="ws-c">
            {p.text}
            {p.marks.map((n) => (
              <Mark key={n} turn={turn} n={n} cite={byN.get(n)} active={isActive(n)} onFootnote={onFootnote} />
            ))}
          </p>
          {p.firstQuotes.map((c) => (
            <blockquote key={c.n} lang="de" className="ws-quote">
              {germanQuote(c.quote)}
            </blockquote>
          ))}
        </div>
      ))}
      {turn.status === 'partial' && <p className="ws-dim">{copy.turnPartial}</p>}
      {turn.unbacked.length > 0 && (
        <div className="ws-unbacked">
          <h3 className="t-label">{copy.unbacked}</h3>
          <ul>
            {turn.unbacked.map((u) => (
              <li key={u}>{u}</li>
            ))}
          </ul>
        </div>
      )}
      {notes.length > 0 && (
        <div className="ws-apparatus" role="group" aria-label={copy.apparatus}>
          {notes.map((c) => (
            <FootnoteNote key={c.n} cite={c} printedPage={c.printed_page} active={isActive(c.n)} onActivate={() => onFootnote(turn.id, c.n)} />
          ))}
        </div>
      )}
      {(turn.status === 'answered' || turn.status === 'partial') && turn.provider && (
        <p className="ws-foot-line">{copy.answeredBy(copy.where[turn.provider], turn.model)}</p>
      )}
    </article>
  );
}

/** The session's turns, oldest first, each a commentary passage. */
export function Commentary({ turns, active, selectedTurn, onFootnote, onSelectTurn }: CommentaryProps) {
  return (
    <>
      {turns.map((t) => (
        <Passage key={t.id} turn={t} active={active} selected={selectedTurn === t.id} onFootnote={onFootnote} onSelectTurn={onSelectTurn} />
      ))}
    </>
  );
}
