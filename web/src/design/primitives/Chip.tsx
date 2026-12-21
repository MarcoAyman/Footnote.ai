import type { HTMLAttributes, ReactNode } from 'react';
import { cx } from './cx';

export type ChipTone = 'neutral' | 'archive' | 'verified' | 'seal' | 'pending' | 'warn';

export interface ChipProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: ChipTone;
  /** A leading dot in the tone colour (status). The text must still say the status: never colour alone. */
  dot?: boolean;
  children: ReactNode;
}

/** A small mono label: document names, statuses, "pending" markers. */
export function Chip({ tone = 'neutral', dot, children, className, ...rest }: ChipProps) {
  return (
    <span className={cx('fn-chip', tone !== 'neutral' && `fn-chip--${tone}`, className)} {...rest}>
      {dot && <i className="fn-chip__dot" aria-hidden="true" />}
      {children}
    </span>
  );
}
