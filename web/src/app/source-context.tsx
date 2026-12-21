import { createContext, useContext, type ReactNode } from 'react';
import type { Source } from '../api/source';

const SourceContext = createContext<Source | null>(null);

export function SourceProvider({ source, children }: { source: Source; children: ReactNode }) {
  return <SourceContext.Provider value={source}>{children}</SourceContext.Provider>;
}

/** The data source (live API or snapshot files) for the current view. */
// eslint-disable-next-line react-refresh/only-export-components
export function useSource(): Source {
  const s = useContext(SourceContext);
  if (!s) throw new Error('useSource() outside <SourceProvider>');
  return s;
}
