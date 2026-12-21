import type { HTMLAttributes, ReactNode } from 'react';
import { cx } from './cx';

export interface PanelProps extends Omit<HTMLAttributes<HTMLElement>, 'title'> {
  /** `plain` paper, `ruled` ink border, `quiet` paper-2 (evidence well), `sheet` a printed statute page. */
  variant?: 'plain' | 'ruled' | 'quiet' | 'sheet';
  title?: ReactNode;
  /** Right side of the head row (buttons, meta). */
  actions?: ReactNode;
  /** Element for the root; a labelled region by default when a title is given. */
  as?: 'section' | 'div' | 'aside' | 'article';
  bodyClassName?: string;
  children: ReactNode;
}

/** A pane of the console: optional head row with a small-caps title, then the body. */
export function Panel({ variant = 'plain', title, actions, as: Tag = 'section', className, bodyClassName, children, ...rest }: PanelProps) {
  return (
    <Tag className={cx('fn-panel', variant !== 'plain' && `fn-panel--${variant}`, className)} {...rest}>
      {(title || actions) && (
        <div className="fn-panel__head">
          {title ? <h2 className="fn-panel__title">{title}</h2> : <span />}
          {actions}
        </div>
      )}
      <div className={cx('fn-panel__body', bodyClassName)}>{children}</div>
    </Tag>
  );
}
