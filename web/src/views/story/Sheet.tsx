import type { ReactNode } from 'react';
import type { SheetBlock } from '../../content/story';

/** Turn `{1}…{/1}` (cited quote n) and `{t}…{/t}` (the twin sentence) into marks. */
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /\{(\d|t)\}(.*?)\{\/\1\}/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(
      m[1] === 't' ? (
        <span key={m.index} className="twin">
          {m[2]}
        </span>
      ) : (
        <mark key={m.index} data-fn={m[1]}>
          {m[2]}
        </mark>
      ),
    );
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

/** A printed statute page (real text), set on the sheet surface. */
export function Sheet({ blocks, className }: { blocks: SheetBlock[]; className?: string }) {
  return (
    <div className={['sheet', className].filter(Boolean).join(' ')} lang="de">
      {blocks.map((b, i) =>
        b.kind === 'furniture' ? (
          <div key={i} className={b.foot ? 'furn foot' : 'furn'}>
            {b.text}
          </div>
        ) : (
          <div key={b.id} className="s" data-s={b.id} data-label={b.label}>
            {b.items.map((it, j) =>
              it.kind === 'h' ? (
                <h4 key={j}>{it.text}</h4>
              ) : it.kind === 'note' ? (
                <p key={j} className="note">
                  {it.text}
                </p>
              ) : (
                <p key={j} className="a" data-a={it.abs}>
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
