import type { ReactNode } from 'react';

/** A key cap. */
export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="fn-kbd">{children}</kbd>;
}
