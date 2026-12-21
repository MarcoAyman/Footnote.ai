import { cx } from './cx';

export interface StampProps {
  /** The stamp text. Default: the refusal stamp. */
  title?: string;
  /** The reason in small type, e.g. "refused by code · before search · no model called". */
  reason?: string;
  /** Play the stamp-down animation once (instant under prefers-reduced-motion). */
  animate?: boolean;
  /** Language of the title (the default stamp text is German). */
  lang?: string;
  className?: string;
}

export const REFUSAL_STAMP = 'Nicht in Ihren Dokumenten';

/** The seal-red refusal stamp. Uses the `#fn-ink` filter from <InkDefs/> for the rough ink edge. */
export function Stamp({ title = REFUSAL_STAMP, reason, animate, lang = 'de', className }: StampProps) {
  const label = reason ? `Stamp: ${title}. ${reason}` : `Stamp: ${title}`;
  return (
    <div className={cx('fn-stamp', animate && 'fn-stamp--in', className)} role="img" aria-label={label}>
      <strong lang={lang}>{title}</strong>
      {reason && <small>{reason}</small>}
    </div>
  );
}

/** SVG filter defs used by the stamp. Render once near the root. */
export function InkDefs() {
  return (
    <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden="true" focusable="false">
      <filter id="fn-ink" x="-5%" y="-10%" width="110%" height="120%">
        <feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves={2} seed={4} result="n" />
        <feDisplacementMap in="SourceGraphic" in2="n" scale={2.2} />
      </filter>
    </svg>
  );
}
