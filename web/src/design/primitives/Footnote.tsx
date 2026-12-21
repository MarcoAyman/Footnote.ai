import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';
import { cx } from './cx';
import { footnoteLabel, threadPath, type Box, type FootnoteRef } from './footnote-geometry';

export interface FootnoteMarkProps {
  cite: FootnoteRef;
  active?: boolean;
  /** Hover, focus or click: the caller opens the page and draws the thread. */
  onActivate?: (n: number) => void;
  onDeactivate?: (n: number) => void;
}

/** The seal-red superscript after a claim. A button: reachable by keyboard, announced in full. */
export function FootnoteMark({ cite, active, onActivate, onDeactivate }: FootnoteMarkProps) {
  return (
    <button
      type="button"
      className={cx('fn-mark', !cite.verified && 'fn-mark--unverified')}
      aria-label={footnoteLabel(cite)}
      aria-pressed={active ?? false}
      data-fn={cite.n}
      onClick={() => onActivate?.(cite.n)}
      onMouseEnter={() => onActivate?.(cite.n)}
      onFocus={() => onActivate?.(cite.n)}
      onMouseLeave={() => onDeactivate?.(cite.n)}
      onBlur={() => onDeactivate?.(cite.n)}
    >
      {cite.n}
    </button>
  );
}

export interface FootnoteNoteProps extends FootnoteMarkProps {
  /** Printed page label if it differs from the PDF page ("S. 178"). */
  printedPage?: string | null;
}

/** One line of the footnote apparatus under an answer: "1 § 573c Abs. 1 S. 1 BGB · A01_bgb.pdf · S. 178 · quote verified". */
export function FootnoteNote({ cite, printedPage, active, onActivate, onDeactivate }: FootnoteNoteProps) {
  return (
    <button
      type="button"
      className="fn-note"
      aria-pressed={active ?? false}
      onClick={() => onActivate?.(cite.n)}
      onMouseEnter={() => onActivate?.(cite.n)}
      onMouseLeave={() => onDeactivate?.(cite.n)}
    >
      <span className="fn-note__k">{cite.n}</span>
      <span>
        {cite.anchor}
        {cite.file ? ` · ${cite.file}` : ''} · S. {printedPage ?? cite.page}{' '}
        {cite.verified ? <span className="fn-note__ok">· quote verified</span> : <span className="fn-note__bad">· not verified, not printed</span>}
      </span>
    </button>
  );
}

const toLocal = (el: Element, origin: DOMRect): Box => {
  const r = el.getBoundingClientRect();
  return { left: r.left - origin.left, top: r.top - origin.top, right: r.right - origin.left, bottom: r.bottom - origin.top };
};

export interface FootnoteThreadProps {
  /** Positioned ancestor that holds both ends; the SVG overlays it. */
  containerRef: RefObject<HTMLElement | null>;
  from: Element | null;
  to: Element | null;
  /** Where the vertical run sits, in container pixels. Default: halfway between the two ends. */
  gutterX?: number;
  /** Draw the line in (dash offset) when the pair changes; off under prefers-reduced-motion. */
  animate?: boolean;
}

/**
 * The footnote thread: an ink line from the superscript to the highlighted quote on the page. Decorative
 * (aria-hidden); the marker's label carries the same information. Recomputes on resize and scroll.
 */
export function FootnoteThread({ containerRef, from, to, gutterX, animate = true }: FootnoteThreadProps) {
  const pathRef = useRef<SVGPathElement>(null);
  const [geo, setGeo] = useState<ReturnType<typeof threadPath> | null>(null);

  const measure = useCallback(() => {
    const box = containerRef.current;
    if (!box || !from || !to) return setGeo(null);
    const origin = box.getBoundingClientRect();
    const a = toLocal(from, origin);
    const b = toLocal(to, origin);
    setGeo(threadPath(a, b, gutterX ?? (a.right + b.left) / 2));
  }, [containerRef, from, to, gutterX]);

  useLayoutEffect(measure, [measure]);

  useEffect(() => {
    const box = containerRef.current;
    if (!box) return;
    const ro = new ResizeObserver(measure);
    ro.observe(box);
    window.addEventListener('scroll', measure, true);
    window.addEventListener('resize', measure);
    return () => {
      ro.disconnect();
      window.removeEventListener('scroll', measure, true);
      window.removeEventListener('resize', measure);
    };
  }, [containerRef, measure]);

  // Draw-in: only when the pair changes, never on scroll re-measures.
  useLayoutEffect(() => {
    const p = pathRef.current;
    if (!p || !animate || typeof p.getTotalLength !== 'function') return;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    const len = p.getTotalLength();
    p.style.transition = 'none';
    p.style.strokeDasharray = `${len}`;
    p.style.strokeDashoffset = `${len}`;
    p.getBoundingClientRect();
    p.style.transition = '';
    p.style.strokeDashoffset = '0';
  }, [from, to, animate]);

  return (
    <svg className="fn-thread" aria-hidden="true" focusable="false">
      {geo && (
        <>
          <path ref={pathRef} d={geo.d} />
          <circle r={2.6} cx={geo.start[0]} cy={geo.start[1]} />
          <circle r={2.6} cx={geo.end[0]} cy={geo.end[1]} />
        </>
      )}
    </svg>
  );
}
