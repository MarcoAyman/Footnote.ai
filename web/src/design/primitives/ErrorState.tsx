import type { ReactNode } from 'react';
import { Button } from './Button';
import { cx } from './cx';

export interface ErrorStateProps {
  /** `error` (seal, announced), `empty` (nothing here yet), `pending` (waits for data not recorded yet or an export). */
  kind?: 'error' | 'empty' | 'pending';
  title: string;
  message?: ReactNode;
  /** API error code and request id, shown in mono so a log line can be found. */
  code?: string;
  requestId?: string;
  onRetry?: () => void;
  action?: ReactNode;
  className?: string;
}

const MARKS = { error: '!', empty: '∅', pending: '—' } as const;

/** One way to say "this did not load" or "nothing here yet", set like a note in the margin. */
export function ErrorState({ kind = 'error', title, message, code, requestId, onRetry, action, className }: ErrorStateProps) {
  return (
    <div className={cx('fn-state', `fn-state--${kind}`, className)} role={kind === 'error' ? 'alert' : 'status'}>
      <span className="fn-state__mark" aria-hidden="true">
        {MARKS[kind]}
      </span>
      <div>
        <p className="fn-state__title">{title}</p>
        {message && <p className="fn-state__msg">{message}</p>}
        {(code || requestId) && (
          <p className="fn-state__code">
            {code}
            {code && requestId ? ' · ' : ''}
            {requestId && `request ${requestId}`}
          </p>
        )}
        {(onRetry || action) && (
          <div className="fn-state__actions">
            {onRetry && (
              <Button size="sm" onClick={onRetry}>
                Try again
              </Button>
            )}
            {action}
          </div>
        )}
      </div>
    </div>
  );
}
