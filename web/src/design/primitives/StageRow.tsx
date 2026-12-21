import type { ReactNode } from 'react';
import { cx } from './cx';

/** API stage statuses plus two UI states: `running` (in flight) and `idle` (waiting for a turn). */
export type StageRowStatus = 'ok' | 'warn' | 'failed' | 'skipped' | 'running' | 'idle';

export interface StageRowProps {
  /** Margin number (1-based display index). */
  n: number;
  /** Stage name as shown, e.g. "Search · three arms". */
  name: string;
  /** Stage code, e.g. "Q3" or "I2". */
  code?: string;
  status?: StageRowStatus;
  /** Duration in ms; `null` shows "—" (not measured). Omit to hide. */
  ms?: number | null;
  children?: ReactNode;
}

const STATUS_TEXT: Record<StageRowStatus, string> = {
  ok: 'ok',
  warn: 'warning',
  failed: 'stopped',
  skipped: 'not run',
  running: 'running',
  idle: 'waiting',
};

/** One stage of the glass box, numbered in the margin like a commentary's Rn. Status is always also written. */
export function StageRow({ n, name, code, status = 'ok', ms, children }: StageRowProps) {
  return (
    <div className={cx('fn-stage', `fn-stage--${status}`)} data-status={status}>
      <span className="fn-stage__n" aria-hidden="true">
        {n}
      </span>
      <div>
        <h3 className="fn-stage__head">
          <span>
            <span className="sr-only">Stage {n}: </span>
            {name}
          </span>
          <span className="fn-stage__meta">
            {code && <span>{code}</span>}
            {ms !== undefined && <span className="tabular">{ms === null ? '—' : `${ms} ms`}</span>}
            {status !== 'ok' && <span className={`fn-stage__status--${status}`}>{STATUS_TEXT[status]}</span>}
          </span>
        </h3>
        {children && <div className="fn-stage__body">{children}</div>}
      </div>
    </div>
  );
}
