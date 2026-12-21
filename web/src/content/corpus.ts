/** Corpus page copy (route `/corpus`). */
export const corpusHead = {
  title: { lead: 'The library:', em: 'one hundred documents, mapped' },
  intro: 'Every document with its family, licence, pages and triage lanes. The Paragraph Atlas places each § leaf on a flat map, coloured by family.',
};

export const columns = [
  { key: 'title', label: 'Document' },
  { key: 'family', label: 'Family' },
  { key: 'licence', label: 'Licence' },
  { key: 'redistributable', label: 'Redistributable' },
  { key: 'pages', label: 'Pages' },
  { key: 'lanes', label: 'Lanes' },
  { key: 'drift', label: 'Drift' },
  { key: 'searchable', label: 'Searchable' },
] as const;

export type ColumnKey = (typeof columns)[number]['key'];

export const atlas = {
  title: 'The Paragraph Atlas',
  caption:
    'Each mark is one § leaf, placed by a 2-D map of its meaning computed at ingest. A question is placed among its nearest passages; distances are approximate. The map shows neighbourhoods, not measured distances.',
  empty: 'The atlas appears once the library is ingested and exported (atlas.bin).',
  pending: 'not exported yet',
  loading: 'Loading the atlas',
  tableTwin: 'Atlas as a table',
  legend: 'Families (select to hide or show)',
  queries: 'Recorded questions placed in the atlas',
  queriesNone: 'No recorded questions yet.',
  fixtureLabel: 'Synthetic fixture for development only: these points and documents are generated, not the library.',
};

/** Text of the canvas readout and its accessible names. */
export const atlasText = {
  explorer: 'Paragraph Atlas explorer. Left and right arrows change family, up and down arrows step through its leaves, Escape clears.',
  hint: 'Hover or focus a mark to see its anchor.',
  leaf: 'Leaf',
  question: 'Question',
  summary: (count: number, families: number, queries: number) =>
    `Paragraph Atlas: ${count.toLocaleString('en')} leaf points in ${families} families, ${queries} placed questions. The table twin below lists the same data.`,
};

export const filters = {
  search: 'Search documents',
  searchHint: 'Title, file, family or licence',
  family: 'Family',
  allFamilies: 'All families',
  licence: 'Licence',
  allLicences: 'All licences',
  redistributable: 'Redistributable only',
  fetchOnly: 'Fetch-only only',
  count: (shown: number, total: number) => `${shown} of ${total} documents`,
  none: 'No document matches these filters.',
  clear: 'Clear filters',
};

export const licenceText = {
  yes: 'yes',
  open: 'yes · open licence',
  no: 'no · fetch-only',
  unknown: '—',
  fetchNote: 'Text is not shipped in public artefacts; the source link is.',
  source: 'source',
};

export const empty = {
  title: 'The library is not in this snapshot yet',
  text: 'It is written by the ingest and export steps. Until then this table stays empty rather than showing invented rows.',
};
