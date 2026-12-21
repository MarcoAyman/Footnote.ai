import type { LibraryDocument } from '../../api/schemas';
import type { ColumnKey } from '../../content/corpus';

/** The manifest's `redistributable` flag: `yes` and `open-licence` may be mirrored, `no` is fetch-only. */
export const isRedistributable = (d: LibraryDocument) => d.redistributable === 'yes' || d.redistributable === 'open-licence';
/** Fetch-only: the manifest says `no`. Unknown (null: the API body does not carry the flag) is neither slice. */
export const isFetchOnly = (d: LibraryDocument) => d.redistributable === 'no';

export interface TableFilters {
  query: string;
  family: string;
  licence: string;
  /** `all`, `redistributable` or `fetch-only`. */
  slice: 'all' | 'redistributable' | 'fetch-only';
}

export const noFilters: TableFilters = { query: '', family: '', licence: '', slice: 'all' };

export function filterDocs(docs: LibraryDocument[], f: TableFilters): LibraryDocument[] {
  const q = f.query.trim().toLowerCase();
  return docs.filter((d) => {
    if (f.family && d.family !== f.family) return false;
    if (f.licence && d.licence !== f.licence) return false;
    if (f.slice === 'redistributable' && !isRedistributable(d)) return false;
    if (f.slice === 'fetch-only' && !isFetchOnly(d)) return false;
    if (!q) return true;
    return [d.title, d.file, d.family, d.licence].some((s) => s.toLowerCase().includes(q));
  });
}

const lanesTotal = (d: LibraryDocument) => Object.values(d.lanes).reduce((a, b) => a + b, 0);

/** Sort key per column; null sorts last in both directions (an unmeasured drift is not "smallest"). */
function keyOf(d: LibraryDocument, col: ColumnKey): string | number | null {
  switch (col) {
    case 'title':
      return d.title;
    case 'family':
      return d.family;
    case 'licence':
      return d.licence;
    case 'redistributable':
      return isRedistributable(d) ? 1 : 0;
    case 'pages':
      return d.pages;
    case 'lanes':
      return lanesTotal(d);
    case 'drift':
      return d.drift ?? null;
    case 'searchable':
      return d.searchable ? 1 : 0;
  }
}

export function sortDocs(docs: LibraryDocument[], col: ColumnKey, dir: 'asc' | 'desc'): LibraryDocument[] {
  const sign = dir === 'asc' ? 1 : -1;
  return [...docs].sort((a, b) => {
    const ka = keyOf(a, col);
    const kb = keyOf(b, col);
    if (ka === null && kb === null) return a.title.localeCompare(b.title, 'de');
    if (ka === null) return 1;
    if (kb === null) return -1;
    const c = typeof ka === 'number' && typeof kb === 'number' ? ka - kb : String(ka).localeCompare(String(kb), 'de', { numeric: true });
    return c !== 0 ? c * sign : a.title.localeCompare(b.title, 'de');
  });
}
