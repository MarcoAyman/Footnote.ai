export interface SkeletonProps {
  /** Number of lines. */
  lines?: number;
  /** Announced once to screen readers in a polite live region. */
  label?: string;
  className?: string;
}

const WIDTHS = ['92%', '78%', '86%', '64%', '81%', '70%'];

/** Loading placeholder: ruled lines on paper, static under prefers-reduced-motion. */
export function Skeleton({ lines = 3, label = 'Loading', className }: SkeletonProps) {
  return (
    <div className={['fn-skel', className].filter(Boolean).join(' ')} role="status" aria-live="polite">
      <span className="sr-only">{label}</span>
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} className="fn-skel__line" style={{ width: WIDTHS[i % WIDTHS.length] }} aria-hidden="true" />
      ))}
    </div>
  );
}
