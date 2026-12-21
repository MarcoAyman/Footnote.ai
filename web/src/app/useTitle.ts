import { useEffect } from 'react';

/** Sets the document title for a view: "<view> · Footnote.ai". */
export function useTitle(view: string) {
  useEffect(() => {
    document.title = view ? `${view} · Footnote.ai` : 'Footnote.ai';
  }, [view]);
}
