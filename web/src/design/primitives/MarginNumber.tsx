import type { ElementType } from 'react';
import { cx } from './cx';

export interface MarginNumberProps {
  n: number | string;
  /** "Rn." for prose margin numbers; stages pass their code (e.g. "Q3"). */
  prefix?: string;
  as?: ElementType;
  className?: string;
}

/** A margin number (Randnummer), the commentary's way of numbering passages; the glass box numbers stages so. */
export function MarginNumber({ n, prefix = 'Rn.', as: Tag = 'span', className }: MarginNumberProps) {
  return (
    <Tag className={cx('fn-rn', className)}>
      {prefix ? `${prefix}\u00a0` : ''}
      {n}
    </Tag>
  );
}
