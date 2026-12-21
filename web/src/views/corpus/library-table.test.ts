import { describe, expect, it } from 'vitest';
import type { LibraryDocument } from '../../api/schemas';
import { filterDocs, noFilters, sortDocs } from './library-table';

const doc = (o: Partial<LibraryDocument>): LibraryDocument =>
  ({ id: 'x', name: 'a.pdf', file: 'a.pdf', title: 'A', family: 'F1', language: 'de', licence: 'L1', redistributable: 'yes', source_url: null, pages: 1, lanes: {}, drift: null, searchable: true, ...o }) as LibraryDocument;

const docs = [
  doc({ id: '1', title: 'Bürgerliches Gesetzbuch', file: 'A01.pdf', pages: 900, drift: 0.2, lanes: { text: 900 } }),
  doc({ id: '2', title: 'Mietvertrag', file: 'C01.pdf', family: 'F2', licence: 'L2', redistributable: 'no', pages: 12, drift: null, searchable: false }),
  doc({ id: '3', title: 'Strafgesetzbuch', file: 'A02.pdf', pages: 400, drift: 0.01 }),
];

describe('library table', () => {
  it('searches title, file, family and licence', () => {
    expect(filterDocs(docs, { ...noFilters, query: 'gesetz' }).map((d) => d.id)).toEqual(['1', '3']);
    expect(filterDocs(docs, { ...noFilters, query: 'c01' }).map((d) => d.id)).toEqual(['2']);
    expect(filterDocs(docs, { ...noFilters, query: 'l2' }).map((d) => d.id)).toEqual(['2']);
  });
  it('filters by family and by the redistributable slice', () => {
    expect(filterDocs(docs, { ...noFilters, family: 'F2' }).map((d) => d.id)).toEqual(['2']);
    expect(filterDocs(docs, { ...noFilters, slice: 'redistributable' }).map((d) => d.id)).toEqual(['1', '3']);
    expect(filterDocs(docs, { ...noFilters, slice: 'fetch-only' }).map((d) => d.id)).toEqual(['2']);
  });
  it('sorts numbers numerically and keeps unmeasured drift last either way', () => {
    expect(sortDocs(docs, 'pages', 'desc').map((d) => d.id)).toEqual(['1', '3', '2']);
    expect(sortDocs(docs, 'drift', 'asc').map((d) => d.id)).toEqual(['3', '1', '2']);
    expect(sortDocs(docs, 'drift', 'desc').map((d) => d.id)).toEqual(['1', '3', '2']);
    expect(sortDocs(docs, 'title', 'asc').map((d) => d.id)).toEqual(['1', '2', '3']);
  });
});
