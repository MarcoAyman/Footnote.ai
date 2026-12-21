/** Proof page copy (route `/proof`). Values come only from results/latest.json; until P6 every cell shows "—". */
export const proofHead = {
  title: { lead: 'The proof page:', em: 'numbers you can recompute' },
  intro: 'The test set is frozen and pushed before any tuning. Every figure is recomputed from run records, three runs per provider, the median reported and all three shown.',
  pending: 'No numbers yet · measured after the eval',
  lock: 'test-set lock sha256',
  runs: 'runs per provider',
};

/** Rows of the forest table, keyed like the metric keys in results/latest.json. */
export const measures = [
  { key: 'correctly_cited', label: 'Answers correctly cited' },
  { key: 'fabricated_quote_rate', label: 'Fabricated-quote rate' },
  { key: 'refusal_accuracy', label: 'Refusal accuracy' },
  { key: 'false_refusal_rate', label: 'False refusal rate' },
  { key: 'section_probe_hit_rate', label: 'Section probe hit rate' },
  { key: 'fused_mrr', label: 'Fused vs single-arm MRR' },
] as const;

export const providersColumns = [
  { key: 'ollama', label: 'Local' },
  { key: 'nvidia', label: 'Cloud' },
] as const;

export const forestCaption =
  'Each row carries its value, a 95% interval drawn to scale, and a link to the test items behind it. Dashed whiskers mark intervals that do not exist yet.';
