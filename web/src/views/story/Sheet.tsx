import type { CSSProperties, ReactNode } from 'react';
import { leafNotes, verifier, type SheetBlock } from '../../content/story';

/** Turn `{1}…{/1}` (cited quote n) and `{t}…{/t}` (the twin sentence) into marks. Quote 1 gets its printed footnote. */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /\{(\d|t)\}(.*?)\{\/\1\}/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1] === 't') {
      out.push(
        <span key={m.index} className="twin">
          {m[2]}
        </span>,
      );
    } else {
      out.push(
        <mark key={m.index} data-fn={m[1]}>
          {m[2]}
        </mark>,
      );
      if (m[1] === '1') {
        out.push(
          <sup key={`${m.index}-fn`} className="fn-printed" aria-hidden="true">
            1
          </sup>,
        );
      }
    }
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/** The leaf note in the right margin: "Abs. 1 · leaf", or "same sentence" beside a twin. */
function marginNote(sectionId: string, abs: number | undefined, text: string): ReactNode {
  if (sectionId === '573c' && abs) {
    return (
      <>
        <span className="mn mn--leaf" aria-hidden="true">
          Abs. {abs} · {leafNotes.leaf}
        </span>
        {abs === 1 && (
          <span className="mn mn--ok" aria-hidden="true">
            {verifier.marginNote}
            <small>{verifier.marginSub}</small>
          </span>
        )}
      </>
    );
  }
  if (text.includes('{t}')) {
    return (
      <span className="mn mn--twin" aria-hidden="true">
        {leafNotes.twin}
      </span>
    );
  }
  return null;
}

/**
 * A printed statute page (real text), set on the sheet surface. Margin notes are decorative (the step text says the
 * same in words); the story stage switches them on per step.
 */
export function Sheet({ blocks, className }: { blocks: SheetBlock[]; className?: string }) {
  return (
    <div className={['sheet', className].filter(Boolean).join(' ')} lang="de">
      {blocks.map((b, i) =>
        b.kind === 'furniture' ? (
          <div key={i} className={b.foot ? 'furn foot' : 'furn'}>
            <span>{b.text}</span>
          </div>
        ) : (
          <div key={b.id} className="s" data-s={b.id} style={{ '--i': i - 1 } as CSSProperties}>
            <span className="mn mn--s" aria-hidden="true">
              {b.label}
              {b.id === '573c' && <small>{leafNotes.parent}</small>}
            </span>
            {b.items.map((it, j) =>
              it.kind === 'h' ? (
                <p key={j} className="sh">
                  {it.text}
                </p>
              ) : it.kind === 'note' ? (
                <p key={j} className="note">
                  {it.text}
                </p>
              ) : (
                <p key={j} className="a" data-a={it.abs} data-twin={it.text.includes('{t}') || undefined} style={{ '--i': j } as CSSProperties}>
                  {marginNote(b.id, it.abs, it.text)}
                  {inline(it.text)}
                </p>
              ),
            )}
          </div>
        ),
      )}
    </div>
  );
}
