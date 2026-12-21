import { useEffect, useRef, useState } from 'react';
import type { Citation } from '../../api/schemas';
import { useResource } from '../../api/useResource';
import { useSource } from '../../app/source-context';
import { cx, ErrorState, Skeleton } from '../../design/primitives';
import { workspaceCopy as copy } from '../../content/workspace';

export interface PageViewerProps {
  /** The active footnote's citation. */
  cite: Citation;
  /** Every citation of the same turn: the ones on this page are marked too, the active one darker. */
  siblings: Citation[];
  sessionId: string | null;
  turnId: string | null;
  /** Session upload (needs `?session_id=`) or library document. */
  sessionScoped: boolean;
  pages: number | null;
  /** The element the footnote thread ends at (the active quote's first box, else the marginal note). */
  onTarget: (el: Element | null) => void;
}

const pct = (x: number) => `${(x * 100).toFixed(3)}%`;

/**
 * The evidence page: the rendered page image with the quote boxes drawn over it as `mark`s, the marginal note
 * ("§ 4 Abs. 1 · p. 2"), the box precision when coarser than words, and the chunk as stored.
 */
export function PageViewer({ cite, siblings, sessionId, turnId, sessionScoped, pages, onTarget }: PageViewerProps) {
  const source = useSource();
  const did = cite.document_id;
  const page = cite.page;
  const scope = { sessionId: sessionScoped ? sessionId : null };
  const key = `${did}:${page}:${scope.sessionId ?? ''}`;
  const img = useResource(`img:${key}`, (s) => source.pageImageUrl(did, page, s, scope));
  const meta = useResource(`meta:${key}:${turnId}:${cite.n}`, (s) => source.pageMeta(did, page, s, { ...scope, turnId, cite: cite.n }));
  const chunk = useResource(`chunk:${cite.chunk_id}:${scope.sessionId ?? ''}`, (s) => source.chunk(cite.chunk_id, s, scope));
  const [broken, setBroken] = useState<string | null>(null);
  /** The rendered image's own aspect ratio wins: the boxes are fractions of the page the image shows. */
  const [natural, setNatural] = useState<number | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const firstBox = useRef<HTMLElement | null>(null);
  const note = useRef<HTMLDivElement>(null);

  const onPage = (c: Citation) => c.boxes.filter((b) => (b.page ?? c.page) === page);
  const here = siblings.filter((c) => c.document_id === did && (c.page === page || c.boxes.some((b) => b.page === page)));
  const activeBoxes = onPage(cite);
  const ratio = natural ?? (meta.status === 'ready' ? meta.data.width / meta.data.height : 595 / 842);
  const url = img.status === 'ready' ? img.data : null;
  const showImage = url !== null && broken !== url;
  const top = activeBoxes[0]?.y ?? 0;

  // Point the thread at the quote and bring it into view inside the evidence pane (not the window).
  useEffect(() => {
    const target = (showImage && firstBox.current) || note.current;
    onTarget(target);
    const box = scroller.current;
    if (box && target && showImage) {
      const r = target.getBoundingClientRect();
      const b = box.getBoundingClientRect();
      if (r.top < b.top || r.bottom > b.bottom) box.scrollTop += r.top - b.top - b.height / 3;
    }
    return () => onTarget(null);
  }, [onTarget, showImage, cite.n, cite.chunk_id, ratio]);

  return (
    <>
      <div className="ws-ev-bar">
        <span>{cite.file}</span>
        <span>
          {copy.pageOf(page, pages)} · {copy.quotesOnPage(here.length)}
        </span>
      </div>
      <p className="ws-ev-strip" aria-live="polite">
        {cite.anchor} · S. {cite.printed_page ?? page}
      </p>
      <div className="ws-ev-scroll" ref={scroller} tabIndex={0} role="group" aria-label={copy.pageScroll(cite.file, page)}>
        <figure className="ws-page">
          <div className="ws-page__sheet" style={{ aspectRatio: String(ratio) }}>
            {img.status === 'loading' && <Skeleton lines={6} label="Loading the page" />}
            {showImage && (
              <img
                src={url}
                alt={copy.pageAlt(cite.file, page)}
                onError={() => setBroken(url)}
                onLoad={(e) => {
                  const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
                  if (w > 0 && h > 0) setNatural(w / h);
                }}
              />
            )}
            {showImage &&
              here.flatMap((c) =>
                onPage(c).map((b, i) => (
                  <mark
                    key={`${c.n}-${i}`}
                    ref={c.n === cite.n && i === 0 ? (el) => void (firstBox.current = el) : undefined}
                    className={cx('ws-mark', c.n === cite.n && 'ws-mark--on')}
                    style={{ left: pct(b.x), top: pct(b.y), width: pct(b.w), height: pct(b.h) }}
                    aria-hidden="true"
                  />
                )),
              )}
            <div className="ws-mnote" ref={note} style={{ top: pct(top) }} aria-hidden="true">
              {cite.anchor} · p. {cite.printed_page ?? page}
              <small>{cite.title ?? cite.file}</small>
            </div>
          </div>
          <figcaption className="sr-only">
            {cite.anchor}, {cite.file}, page {page}
          </figcaption>
        </figure>
        {!showImage && img.status !== 'loading' && <p className="ws-dim">{copy.pageImageMissing}</p>}
        {cite.box_precision !== 'word' && copy.precision[cite.box_precision] && <p className="ws-precision">{copy.precision[cite.box_precision]}</p>}
        {(!showImage || activeBoxes.length === 0) && (
          <blockquote lang="de" className="ws-quote">
            {cite.quote}
          </blockquote>
        )}
        <section className="ws-chunk" aria-label={copy.chunkHead}>
          <h3 className="t-label">{copy.chunkHead}</h3>
          {chunk.status === 'loading' && <Skeleton lines={3} label="Loading the chunk" />}
          {chunk.status === 'error' &&
            (chunk.error.code === 'snapshot_missing' ? (
              <ErrorState kind="pending" title="Not in this snapshot" />
            ) : (
              <ErrorState title="The chunk did not load" message={chunk.error.message} code={chunk.error.code} onRetry={chunk.reload} />
            ))}
          {chunk.status === 'ready' && (
            <>
              <p className="ws-chunk__path">
                {chunk.data.id} · {[...chunk.data.path, chunk.data.anchor].join(' › ')}
              </p>
              <p className="ws-chunk__text" lang="de">
                {chunk.data.text}
              </p>
            </>
          )}
        </section>
      </div>
    </>
  );
}
