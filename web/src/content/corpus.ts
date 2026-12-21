/** Corpus page copy (route `/corpus`). */
export const corpusHead = {
  title: { lead: 'The library:', em: 'one hundred documents, mapped' },
  intro: 'Every document with its family, licence, pages and triage lanes. The Paragraph Atlas places each § leaf on a flat map, coloured by family.',
};

export const columns = ['Document', 'Family', 'Licence', 'Pages', 'Lanes', 'Drift', 'Searchable'] as const;

export const atlas = {
  title: 'The Paragraph Atlas',
  caption: 'Each dot is one § leaf, placed by a 2-D map of its meaning computed at ingest. A question is placed among its nearest passages; distances are approximate.',
  empty: 'The atlas appears once the library is ingested and exported (atlas.bin).',
  tableTwin: 'Atlas as a table',
};

export const empty = {
  title: 'The library is not in this snapshot yet',
  text: 'It is written by the ingest and export steps. Until then this table stays empty rather than showing invented rows.',
};
