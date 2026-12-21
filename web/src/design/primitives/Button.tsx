import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { Link, type LinkProps } from 'react-router';
import { cx } from './cx';

export type ButtonVariant = 'primary' | 'ghost' | 'quiet' | 'seal';

interface Common {
  variant?: ButtonVariant;
  size?: 'sm' | 'md';
  /** Draws a trailing arrow that nudges on hover (calls to action). */
  arrow?: boolean;
  children: ReactNode;
}

export type ButtonProps = Common & ButtonHTMLAttributes<HTMLButtonElement>;

function classes(variant: ButtonVariant, size: 'sm' | 'md', extra?: string) {
  return cx('fn-btn', `fn-btn--${variant}`, size === 'sm' && 'fn-btn--sm', extra);
}

/** A button. Always `type="button"` unless told otherwise, so it never submits a form by accident. */
export function Button({ variant = 'ghost', size = 'md', arrow, children, className, type, ...rest }: ButtonProps) {
  return (
    <button type={type ?? 'button'} className={classes(variant, size, className)} {...rest}>
      {children}
      {arrow && (
        <span className="fn-btn__arrow" aria-hidden="true">
          →
        </span>
      )}
    </button>
  );
}

export type ButtonLinkProps = Common & LinkProps;

/** A router link styled as a button (navigation, not an action). */
export function ButtonLink({ variant = 'primary', size = 'md', arrow, children, className, ...rest }: ButtonLinkProps) {
  return (
    <Link className={classes(variant, size, className)} {...rest}>
      {children}
      {arrow && (
        <span className="fn-btn__arrow" aria-hidden="true">
          →
        </span>
      )}
    </Link>
  );
}
