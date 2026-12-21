/** Proof page copy (route `/proof`). Values come only from results/latest.json; until P6 every cell shows "—". */
export const proofHead = {
  title: { lead: 'The proof page:', em: 'numbers you can recompute' },
  intro: 'The test set is frozen and pushed before any tuning. Every figure is recomputed from run records, three runs per provider, the median reported and all three shown.',
  pending: 'No numbers yet · measured after the eval',
  lock: 'test-set lock sha256',
  runs: 'runs per provider',
  headline: 'headline provider',
};

/** What an empty state says; the same wording everywhere a number is missing. */
export const noRun = {
  short: 'no recorded run yet',
  title: 'No recorded run yet',
  text: 'Nothing on this page is measured until the evaluation has run on the frozen test set and its results are exported. Until then every value stays "—" rather than a placeholder number.',
};

export type MeasureKind = 'rate' | 'score';

/** Rows of the forest table, keyed like the metric keys in results/latest.json (definitions: plan 10.5). */
export const measures: { key: string; label: string; kind: MeasureKind; headline?: boolean }[] = [
  { key: 'mrr_at_10', label: 'Quote-level MRR@10', kind: 'score', headline: true },
  { key: 'correctly_cited', label: 'Answers correctly cited', kind: 'rate', headline: true },
  { key: 'refusal_accuracy', label: 'Refusal accuracy', kind: 'rate', headline: true },
  { key: 'recall_at_5', label: 'Recall@5', kind: 'rate' },
  { key: 'recall_at_10', label: 'Recall@10', kind: 'rate' },
  { key: 'ndcg_at_10', label: 'nDCG@10', kind: 'score' },
  { key: 'page_mrr_at_10', label: 'Page-level MRR@10', kind: 'score' },
  { key: 'exact_citation', label: 'Exact citation (of answered)', kind: 'rate' },
  { key: 'fabricated_quote_rate', label: 'Fabricated-quote rate', kind: 'rate' },
  { key: 'false_refusal_rate', label: 'False refusal rate', kind: 'rate' },
];

export const headlineCards: Record<string, { what: string }> = {
  mrr_at_10: { what: '1 ÷ rank of the first relevant leaf in the fused top 10, over answerable questions.' },
  correctly_cited: { what: 'Not refused, a citation that matches the gold quote, every quote re-verified, none failed; over all answerable questions.' },
  refusal_accuracy: { what: 'Refused ÷ unanswerable. Partial and failed answers count as not refused.' },
};

export const providersColumns = [
  { key: 'ollama', label: 'Local' },
  { key: 'nvidia', label: 'Cloud' },
] as const;

export const forestCaption =
  'Each row carries its value for the local and the cloud provider, and the local 95% interval drawn to scale on a 0 to 1 axis. Dashed whiskers mark intervals that do not exist yet.';

export const sections = {
  headline: 'Headline measures',
  all: 'Every measure, both providers',
  types: 'By question type',
  typesIntro: 'The same measure split by the kind of question (plan 10.1). Refusals are never reported as one number: by code, evidence, model and verification.',
  slice: 'The redistributable slice',
  sliceIntro:
    'Items whose gold passages are all in redistributable documents, scored on a separate index built from the public mirror. Anyone with the mirror can re-run this slice; the all-100 run stays the headline.',
  run: 'Run record',
  runIntro: 'Models, digests, dates and the run ids behind every number above.',
  prereg: 'Pre-registration',
  preregIntro: 'The metrics, thresholds and the test set were fixed in writing before any tuning. The test set is a hash commitment in git; the questions are published at the freeze.',
};

/** Question types of the test set (plan 10.1), in table order. */
export const questionTypes = [
  { key: 'A1', label: 'A1 exact anchor' },
  { key: 'A2', label: 'A2 meaning' },
  { key: 'A3', label: 'A3 table and number lookup' },
  { key: 'A4', label: 'A4 contract and terms clauses' },
  { key: 'A5', label: 'A5 version traps' },
  { key: 'A6', label: 'A6 English and cross-lingual' },
  { key: 'U1', label: 'U1 law neither held nor cited' },
  { key: 'U2', label: 'U2 in-domain, not covered' },
  { key: 'U3', label: 'U3 false premise' },
] as const;

export const typeMeasures = [
  { key: 'correctly_cited', label: 'Correctly cited', kind: 'rate' },
  { key: 'mrr_at_10', label: 'MRR@10', kind: 'score' },
  { key: 'refusal_accuracy', label: 'Refusal accuracy', kind: 'rate' },
] as const;

export const sliceMeasures = ['mrr_at_10', 'correctly_cited', 'refusal_accuracy'] as const;

/** Links to the frozen pre-registration (they resolve once the freeze tag is pushed). */
export const preregLinks = [
  { label: 'PREREGISTRATION.md (metric definitions, thresholds)', href: 'https://github.com/MarcoAyman/Footnote.ai/blob/testset-de_v1-frozen/eval/PREREGISTRATION.md' },
  { label: 'de_v1.lock (test-set hash commitment)', href: 'https://github.com/MarcoAyman/Footnote.ai/blob/testset-de_v1-frozen/eval/testset/de_v1.lock' },
  { label: 'LABELLING.md (how items were written and checked)', href: 'https://github.com/MarcoAyman/Footnote.ai/blob/testset-de_v1-frozen/eval/LABELLING.md' },
];
export const preregNote = 'The links point at the annotated tag testset-de_v1-frozen, which is pushed at the freeze; before that they do not resolve.';

export const targetsNote = 'Targets from the demo page, reported whether met or not: Recall@5 at least 0.85, exact citation at least 95%, refusal accuracy at least 90%, false refusals at most 5%.';
