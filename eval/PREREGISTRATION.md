# Pre-registration: test set `de_v1`

Written before any tuning, at the freeze. The annotated tag `testset-de_v1-frozen` points at the commit that holds
this file, `eval/testset/de_v1.lock`, `eval/LABELLING.md` and `eval/tools/`. Anything below that changes after the
tag is a deviation (last section) and is reported as one.

## 1. What is frozen

| Artefact | Role |
|---|---|
| `eval/testset/de_v1.lock` | sha256 of `dev.jsonl` and `test.jsonl`, item counts per split and type, group ids per split, split seed |
| `eval/tools/text.py` | page text (`pdftotext`), `normalise()`, `squash()`, canonical quote offsets, content tokens (own stopwords and stemmer) |
| `eval/tools/metrics.py` | every metric definition below; canonical JSON output |
| `eval/tools/bootstrap.py` | CI method |
| `eval/tools/baseline_bm25.py`, `eval/tools/anchor_regex.py` | independent baseline and anchor rule used to build and check the items |
| `eval/tools/group_split.py`, `eval/tools/items.py`, `eval/tools/hydrate.py` | split, schema and code checks, quote rebuild by offsets |

The split files themselves (`eval/testset/de_v1/{dev,test}.jsonl`) stay git-ignored until the ship phase; the
lock proves later that they did not change. None of `eval/tools/` imports `src/footnote` (enforced by an AST
scan in `tests/unit/eval_tools/test_no_import.py`).

## 2. Test set

200 items: **dev 60** (48 answerable, 12 unanswerable; tuning allowed) and **test 140** (112 answerable,
28 unanswerable; headline only, never used for tuning). By type:

| Type | dev | test | What it tests |
|---|---:|---:|---|
| A1 exact anchor (§, Art., Rn., Az. in the question) | 11 | 23 | anchor arm, citation precision |
| A2 meaning (no anchor, paraphrased professional German) | 19 | 41 | dense + BM25 |
| A3 table and number lookup | 6 | 14 | table rows |
| A4 contract and terms clauses | 6 | 14 | generic chunker |
| A5 version traps | 0 | 6 | right version (test only) |
| A6 English and cross-lingual | 6 | 14 | bilingual retrieval |
| U1 named law neither held nor cited | 4 | 10 | refusal by code |
| U2 in-domain, not covered | 6 | 14 | refusal by grade or model |
| U3 false premise or out-of-range figure | 2 | 4 | no invention |

How the items were made, reviewed and split is in `eval/LABELLING.md`.

## 3. Metrics (definitions frozen)

Text basis: `pdftotext` page text, normalised by `eval/tools/text.py`. Content tokens = lowercase alphanumeric runs
of the normalised text, German and English stopwords removed, light suffix stemmer, distinct. A gold *target* is
one gold entry; its *alternatives* are itself plus the `alt_gold` entries that point at it (`alt_for`).

| Metric | Definition | Denominator |
|---|---|---|
| **MRR@10 (headline)** | 1 / rank of the first leaf in the fused top 10 that is relevant to any target, else 0. Relevant (quote level) = the leaf's file is an alternative's file and the leaf text holds ≥ 60% of that alternative quote's content tokens. | answerable |
| Recall@5, Recall@10 | share of targets with a relevant leaf in the top k | answerable |
| nDCG@10 | binary gain; a leaf gains 1 when relevant to a target not credited at a higher rank (each target once); IDCG over min(#targets, 10) ranks | answerable |
| Page-level MRR@10 | relevance = alternative's file and overlapping page sets; reported beside, never the headline | answerable |
| **Correctly cited (headline)** | status `answered` or `partial`; every raw citation re-verified (below); at least one citation in an alternative's file whose content tokens overlap that alternative's quote by ≥ 50% of the shorter one | all answerable (provider, schema and missing results count as wrong) |
| Exact citation (demo target) | correctly cited ÷ answered answerable | answered answerable |
| Fabricated-quote rate | raw citations failing re-verification ÷ all raw citations | answered items |
| **Refusal accuracy (headline)** | status `refused` (any reason) ÷ unanswerable; `partial` and `failed` count as not refused; always also shown for U1 (by code) and U2+U3 (by evidence or model), and as counts by reason (code, grade, model, verify) | unanswerable |
| False refusal rate | refused ÷ answerable; `failed` reported separately | answerable |
| Answer correctness (judged, secondary, uncalibrated) | judge score 1–5 against the reference answer and gold, correct if ≥ 4; reported for answered and for all answerable; never a headline | answered; all answerable |

**Citation re-verification** (independent of `answer/verify.py`): the cited file is a corpus file and
`squash(quote)` is a substring of `squash(page text)` of the cited page, or of that page joined with the next one,
in raw or layout `pdftotext` mode. `squash` = normalise, lowercase, keep alphanumerics only.

**Run-record contract** (`metrics.py --results`): one JSON object per item with `item_id`, `status`
(`answered|partial|refused|failed`), `refusal_reason`, `retrieved` (fused top 10 leaves, rank 1 first, each with
`file`, `pages`, `text`), `citations` (raw, before any cut: `file`, `page`, `quote`) and `judge_score`. An item
absent from the results counts as `failed`.

Targets, reported whether met or not: Recall@5 ≥ 0.85, exact citation ≥ 95%, refusal accuracy ≥ 90%, false
refusals ≤ 5%.

## 4. Confidence intervals

Percentile bootstrap, 10,000 resamples of items with replacement, numpy `PCG64` seeded 20261221, 95% interval
(numpy's default linear interpolation); a fresh generator per call, so a rescore is byte-identical. Comparisons use
the paired bootstrap (both arms resampled with the same item indices). Every number is printed with its n and CI.
Output is canonical JSON: sorted keys, compact separators, floats rounded to 6 decimals.

## 5. Headline rule

- **Headline provider: local Ollama** (`qwen3.5:9b-16k`). The NVIDIA answerer (pinned in eval) is always shown
  beside it, never instead of it.
- **Three pinned test runs per provider** (`make eval-repro`). The headline is the run with the **median
  correctly-cited count**; every headline metric comes from that one run. All three runs and their spread are
  published.
- Eval mode: no fallback, no model walk; pins `{provider, model, judge_model}` resolved in stage 0 and identical
  across the three runs or the set aborts. A provider error after the retry budget makes the item `failed` and it
  counts against every metric; a run with more than 5% failed items is `invalid` and never a headline.
- **Judge** (family rule, plan 7.4): the drafter is Gemma (`eval/LABELLING.md`), so a Gemma judge never qualifies.
  For the local (Qwen) answerer the judge is the first available of `nvidia/nemotron-3.5-super…`,
  `qwen/qwen4-35b-a3b` whose family differs from Qwen and Gemma; for the NVIDIA answerer, likewise differing from
  NVIDIA and Gemma. If none qualifies, the judged metric is reported as "not run".
- The test split runs only through `make eval SPLIT=test`, only after the `eval-freeze` tag, only from a clean tree
  whose config digest equals that tag's. Every test execution, whatever its outcome, is appended to the tracked
  `eval/test_runs.jsonl`, and the README states the count.
- The raw number is the headline. When `eval/errata_de_v1.md` lists items, an errata-adjusted number sits next to
  it, labelled as such. The redistributable slice is reported separately on its own index.

## 6. Tuning rules (dev split only)

1. **Starting config** (in `config/settings.yaml`): RRF k 60, equal arm weights (anchor 1, BM25 1, dense 1), top 50
   per arm, fused top 10, evidence-grade thresholds at their P4 defaults (set by P4 before its first dev run).
2. **Retrieval grid**, one pass on dev: RRF k ∈ {30, 60} × anchor weight ∈ {1, 2} × BM25 weight ∈ {0.5, 1}
   (8 points); argmax dev MRR@10; ties go to the simpler setting (k 60, weights 1). All 8 results are published in
   `docs/results/dev_arms.json`.
3. **Refusal thresholds:** maximise dev refusal accuracy subject to dev false refusals ≤ 5%; the chosen point is
   reported with its dev curve.
4. **Structural changes after the grid** (compound splitter, embedder ablation, chunk rules): adopted only if the
   paired bootstrap 95% CI of ΔMRR@10 on dev excludes 0 in their favour. Every attempt, adopted or not, is logged in
   `docs/eval.md`.
5. Tuning ends with the `eval-freeze` tag. No setting changes after it for a headline run.

## 7. Deviations

Any of these after `testset-de_v1-frozen` is a deviation. It is listed in `docs/eval.md` with date, reason and the
affected numbers, and the README links it:

- any edit to `dev.jsonl` or `test.jsonl` (a lock mismatch), or any item added, removed or relabelled;
- any change to a metric definition, threshold, token rule, normalisation or the CI method (`eval/tools/` above);
- choosing a headline provider or run other than the rule in section 5, or reporting a metric without its n and CI;
- any tuning decision that looked at the test split, or a test run missing from `eval/test_runs.jsonl`;
- tuning outside the rules in section 6.

Not deviations: fixes recorded in `eval/errata_de_v1.md` (they never edit the split files and are reported as a
separate errata-adjusted number), and bug fixes to `eval/tools/` that leave every output on the frozen set
byte-identical (shown by a rescore of a stored run).

## 8. Amendment, 2026-12-21 (written before any test run)

These are deviations under section 7. Each is logged in `docs/eval.md` and linked from the README.

1. **Headline provider: NVIDIA API** (`nvidia/nemotron-3.5-super-vl-120b-a12b`) instead of local Ollama. Reason:
   time. Three local test runs need about 15 GPU hours, and the local answer prompt has not passed the tuning rule
   yet (see 2). The local test runs follow later. If they need any setting change, that is a new freeze tag and a
   new deviation. The section 5 rule is unchanged otherwise: three pinned runs, the headline is the median
   correctly-cited run, all three runs are published.
2. **Answer prompt change after the retrieval grid.** The prompt is not a section 6 setting. The original prompt
   refused 46 of 48 answerable dev items on NVIDIA, with the gold quote in context for 44. Three rewrites were run on
   dev. A rewrite was adopted only if the paired bootstrap 95% CI of Δ correctly-cited on dev excluded 0 in its
   favour, the fabricated rate was not worse and refusal accuracy was not worse (the 6.4 rule, applied to the
   headline answer metric). Candidate 1 passed on NVIDIA (0.0 → 0.521, CI 0.375 to 0.667) and was adopted as the
   smallest passing change. On local, candidates 1 and 2 raised correctly cited but the fabricated rate also rose,
   so they did not pass; local stays open.
3. **Judged answer correctness: not run.** The eval runner has no judge stage yet. The secondary judged metric is
   reported as not run, not as a score.
