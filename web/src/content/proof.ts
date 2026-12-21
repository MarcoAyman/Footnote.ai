/** Proof page copy (route `/proof`). Values come only from the results/*.json files `make export` writes; a missing value shows "—". */
export const proofHead = {
  title: { lead: 'The proof page:', em: 'numbers you can recompute' },
  intro: 'The test set was frozen and tagged before any tuning. Every figure comes from a recorded test run, and make rescore recomputes it from the run record byte for byte. Each provider reports its median run; every run is listed under Run record.',
  pending: 'No numbers yet · measured after the eval',
  lock: 'test-split sha256 (committed in de_v1.lock)',
  runs: 'test runs of the headline provider',
  headline: 'headline provider',
};

/** What an empty state says; the same wording everywhere a number is missing. */
export const noRun = {
  short: 'no recorded run yet',
  title: 'No recorded run yet',
  text: 'Nothing on this page is measured until the evaluation has run on the frozen test set and its results are exported. Until then every value stays "—" rather than a placeholder number.',
};

export type MeasureKind = 'rate' | 'score';

/** Rows of the forest table, keyed like the metric keys in results/latest.json (definitions: eval/PREREGISTRATION.md). */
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
  "Each row carries its value for the local and the cloud provider, and the headline provider's 95% interval drawn to scale on a 0 to 1 axis. A dashed whisker marks a missing interval.";

export const sections = {
  headline: 'Headline measures',
  all: 'Every measure, both providers',
  types: 'By question type',
  typesIntro: 'The same measures split by the kind of question. Refusal accuracy is split as well: U1 questions are refused by code, U2 and U3 by grade or by the model.',
  slice: 'The redistributable slice',
  sliceIntro:
    'Items whose gold passages all lie in redistributable documents, to be scored on an index built from the public mirror alone, so that anyone with the mirror can check them. The run over all 100 documents stays the headline.',
  run: 'Run record',
  runIntro: 'Models, digests, dates and the run ids behind every number above, and the dev-split tuning that fixed the settings.',
  prereg: 'Pre-registration',
  preregIntro: 'The metrics, thresholds and the test set were fixed in writing before any tuning. The test set is a hash commitment in git; the published copies in eval/testset/de_v1_public/ cut excerpts from fetch-only PDFs to their first words.',
};

/** Question types of the test set (eval/LABELLING.md), in table order. */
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

/** Links to the frozen pre-registration at the freeze tag. */
export const preregLinks = [
  { label: 'PREREGISTRATION.md (metric definitions, thresholds)', href: 'https://github.com/MarcoAyman/Footnote.ai/blob/testset-de_v1-frozen/eval/PREREGISTRATION.md' },
  { label: 'de_v1.lock (test-set hash commitment)', href: 'https://github.com/MarcoAyman/Footnote.ai/blob/testset-de_v1-frozen/eval/testset/de_v1.lock' },
  { label: 'LABELLING.md (how items were written and checked)', href: 'https://github.com/MarcoAyman/Footnote.ai/blob/testset-de_v1-frozen/eval/LABELLING.md' },
];
export const preregNote = 'The links point at the annotated tag testset-de_v1-frozen, the commit that froze the test set before tuning. Later amendments are recorded in section 8 of the current PREREGISTRATION.md.';

export const targetsNote = 'Pre-registered targets, reported whether met or not: Recall@5 at least 0.85, exact citation at least 95%, refusal accuracy at least 90%, false refusals at most 5%.';

/** Said under the headline cards for a provider with no value in results/latest.json. */
export const noProviderRun = (label: string) => `${label}: no test-split run is recorded, so its cells show "—".`;

/** Said under the slice table when no run on the redistributable slice is recorded. */
export const noSliceRun = 'No run on the redistributable slice is recorded: the slice index and its eval run are not built yet, so this table shows "—".';

/** Titles of the run-record tables (results/providers.json, repro.json, dev_arms.json). */
export const tables = {
  providers: 'Providers, models and digests',
  repro: 'Every test run (the median run is the headline)',
  devArms: 'Retrieval grid on the dev split (tuning only, never a headline)',
};
