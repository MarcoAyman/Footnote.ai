# Evaluation log

Every tuning attempt on the dev split, adopted or not (PREREGISTRATION 6), and every deviation (PREREGISTRATION 7). Numbers come from run records under `runs/` and the files in `docs/results/`.

## 2026-12-21: retrieval grid and refusal thresholds (`make tune`)

Retrieval-only dev runs, 60 items (48 answerable, 12 unanswerable). Full table: `docs/results/dev_arms.json`.

| RRF k | anchor | BM25 | MRR@10 | 95% CI | run |
|---:|---:|---:|---:|---|---|
| 60 | 1.0 | 1.0 | 0.683738 (start) | 0.575984-0.787326 | `20261221-182814_tune-dev_448827da` |
| 60 | 1.0 | 0.5 | 0.652803 | 0.542559-0.759379 | `20261221-182831_tune-dev_6d48f3a5` |
| 60 | 2.0 | 1.0 | 0.651992 | 0.540509-0.761548 | `20261221-182844_tune-dev_1c50bedd` |
| 60 | 2.0 | 0.5 | 0.617386 | 0.500025-0.729523 | `20261221-182857_tune-dev_ffd381a5` |
| 30 | 1.0 | 1.0 | 0.686483 (chosen) | 0.579539-0.790133 | `20261221-182910_tune-dev_cf688b7d` |
| 30 | 1.0 | 0.5 | 0.657027 | 0.548544-0.762153 | `20261221-182923_tune-dev_dfe8b7e6` |
| 30 | 2.0 | 1.0 | 0.667932 | 0.556324-0.777431 | `20261221-182937_tune-dev_2e38c0ec` |
| 30 | 2.0 | 0.5 | 0.620569 | 0.505141-0.731135 | `20261221-182949_tune-dev_f2c8c6fd` |

- Grid winner: RRF k 30, anchor 1.0, BM25 1.0, dense 1.0; MRR@10 0.686483 against 0.683738 for the starting config. Adopted (the grid is pre-registered).
- Refusal thresholds (curve: `docs/results/dev_refusal_curve.json`, run `20261221-182910_tune-dev_cf688b7d`): grade_low_min 0.61, grade_ok_min 0.61. Dev refusal accuracy 0.666667 (8 refused), false refusals 0.020833 (1); the starting 0.30 gave 0.416667 / 0.0. Basis: retrieval-stage refusals (Q2 law not in scope, Q4 grade none), the only ones a threshold moves; model and verify refusals come on top in a full run. grade_ok_min refuses nothing and keeps its starting 0.50 unless grade_low_min is higher.
- No structural change tried. No deviation.

## 2026-12-21: first full dev run on local (`make eval SPLIT=dev PROVIDER=ollama`)

Run `20261221-183029_eval-dev_cfd15af1`, tuned config, local answerer `qwen3.5:9b-16k`, judge not run. Numbers from
its run record under `runs/` (`docs/results/dev_run.json` now holds the adopted NVIDIA run, below). `make rescore`
reproduces every metric file of this run byte for byte.

| Metric | Value | 95% CI | n |
|---|---:|---|---:|
| MRR@10 | 0.686483 | 0.579539-0.790133 | 48 |
| Correctly cited | 0.208333 | 0.104167-0.333333 | 48 |
| Exact citation (of answered) | 0.714286 | 0.428571-0.928571 | 14 |
| Fabricated-quote rate | 0.114286 | 0.027027-0.236842 | 14 |
| Refusal accuracy | 1.0 | 1.0-1.0 | 12 |
| False refusal rate | 0.625 | 0.479167-0.75 | 48 |

- Status `invalid`: 4 of 60 items failed (0.066667 > 0.05), all `schema_failed` after the one repair call.
- 29 of 48 answerable items were refused by the model (`not_covered`); in 26 of them the gold quote was in the
  selected context, so the loss is on the generation side, not retrieval. Refusals of unanswerable items: 5 by code,
  3 by grade, 4 by the model.
- Nothing was changed after this run: a prompt or model change is outside the pre-registered tuning rules and is
  left as an open item.

## 2026-12-21: answer prompt, over-refusal and schema failures (structural change)

Diagnosis from run `20261221-183029_eval-dev_cfd15af1` (local, original prompt):

- Over-refusal. 29 of 48 answerable items were refused by the model, and 26 of them had the gold quote in the
  context. The refusal reasons share one pattern: the model refuses when a passage answers only part of the question,
  answers it in other words, or carries a different article or section label than the question. Rule 3 ("Do the same
  when the question needs a law, document or fact that is not in the passages") and "never fill gaps" invite this.
  A named law outside the scope is already refused by code (Q2), so the model-side clause only duplicated that check.
- Invalid JSON. All 4 schema failures are `duplicate_n`, still there after the repair call: the model numbered
  citations by passage, so two quotes from S1 both got n 1. It was not truncation (the longest failed reply used 709
  of 2048 output tokens), and keys and types were valid.
- Fabricated quotes (checked after candidate 1 local). Of the 17 failing raw citations, 7 were proven verbatim by Q8
  on the cited page and fail only the metric's `pdftotext` re-check (docling and `pdftotext` lay out tables, columns
  and line breaks differently). 5 carried a wrong source label and 5 were not verbatim. Q8 also cut quotes that
  dropped bullet signs, table bars or a line-break hyphen.

Candidates (each adds to the one before; prompt text in the commit):

- C1 `685bafc`: rule 3 rewritten. The answer is "answered" when any passage answers the question or a part of it,
  uncovered parts are named in `reason`, and "not_covered" is used only when no passage answers any part. A passage
  only on the same topic, or about a different case, does not count. The "law, document or fact" clause is gone. Rule
  2: citations are numbered 1, 2, 3, ...; n is not the passage number.
- C2 `fdae41f`: C1 plus quotes as one unbroken piece of 6 to 25 words, only the words the sentence rests on, source =
  the passage the quote comes from, at most 8 citations, and cites only to existing n.
- C3 `2e3aa66`: C2 plus keep bullet signs, table bars and line-break hyphens, and quote the whole row for a table value.

Adoption rule: the paired bootstrap 95% CI of Δ correctly cited against the original prompt (`eval/tools/bootstrap.py`,
same items) must exclude 0 in the candidate's favour, and the fabricated-quote rate and refusal accuracy (12
unanswerable) must not get worse (point estimates). Ties, meaning a paired CI between two passing candidates that
includes 0, go to the smaller change. The safety properties are unchanged: verbatim check (Q8), at least one cite per
sentence (schema), passages only, refusal when nothing covers the question.

Local, `qwen3.5:9b-16k`:

| Prompt | Run | Correctly cited (95% CI) | Δ vs original (paired CI) | Fabricated | Refusal acc. | Failed |
|---|---|---|---|---:|---:|---:|
| original | `20261221-183029_eval-dev_cfd15af1` | 0.208333 (0.104167-0.333333) | | 0.114286 (4/35) | 1.0 | 4 (invalid) |
| C1 | `20261221-185814_eval-dev_4d641d96` | 0.5 (0.354167-0.645833) | +0.291667 (0.125-0.458333) | 0.147826 (17/115) | 1.0 | 1 |
| C2 | `20261221-191011_eval-dev_2a1f5cba` | 0.5625 (0.416667-0.708333) | +0.354167 (0.1875-0.520833) | 0.161616 (16/99) | 1.0 | 0 |
| C3 | `20261221-192217_eval-dev_1729d35f` | interrupted at item 11 of 60 (local GPU use stopped) | | | | |

- Locally, C1 and C2 lift correctly cited, but the fabricated point estimate rises. The paired CI of that Δ includes
  0 (C1 -0.103448 to 0.155267, C2 -0.101853 to 0.178574), but the rule asks for "not worse", so neither passes
  locally. Local tuning comes later. All measurement after this point is on NVIDIA.

NVIDIA, `nvidia/nemotron-3.5-super-vl-120b-a12b` (`make eval SPLIT=dev PROVIDER=nvidia`):

| Prompt | Run | Correctly cited (95% CI) | Δ vs original (paired CI) | Fabricated | Refusal acc. | Failed |
|---|---|---|---|---:|---:|---:|
| original | `20261221-192446_eval-dev_f68a1021` | 0.0 (0.0-0.0) | | 0.333333 (1/3) | 1.0 | 0 |
| C1 | `20261221-192850_eval-dev_d2f10aca` | 0.520833 (0.375-0.666667) | +0.520833 (0.375-0.666667) | 0.095238 (12/126) | 1.0 | 0 |
| C2 | `20261221-194444_eval-dev_05218edf` | 0.5625 (0.416667-0.708333) | +0.5625 (0.416667-0.708333) | 0.098361 (12/122) | 1.0 | 0 |
| C3 | `20261221-193642_eval-dev_8455ad2c` | 0.5625 (0.416667-0.708333) | +0.5625 (0.416667-0.708333) | 0.101695 (12/118) | 1.0 | 0 |

- With the original prompt the NVIDIA model refuses 46 of 48 answerable items, with gold in context for 44. This is
  the same rule-3 pattern, only stronger.
- C1, C2 and C3 all pass against the original prompt. C2 vs C1: Δ +0.041667 (paired CI -0.041667 to 0.125). C3 vs
  C1: Δ +0.041667 (-0.0625 to 0.145833). Both are ties, so the smaller change wins: **C1 adopted** (commit `fa05722`
  restores its text on top of C2 and C3). C1 also has the lowest fabricated rate of the three. False refusals 0.229167
  (was 0.979167).
- `docs/results/dev_run.json` describes the NVIDIA C1 run (the adopted config).
- Run notes: C2 on NVIDIA ran with `FOOTNOTE_SETTINGS` pointing `paths.prompts_dir` at a copy of the C2 prompt
  (`fdae41f`), so the branch did not have to be checked out at an old commit. Its `config_digest` therefore does not
  pin the prompt bytes. Other commits landed on the branch between runs; they touch only comments, docstrings, tests,
  README and web files. NVIDIA runs C1 and C3 show `git_dirty` because of uncommitted files outside `config/` and
  `src/`.

## 2026-12-21: deviations before the test runs (PREREGISTRATION section 8)

- **Headline provider changed to NVIDIA** (`config/settings.yaml` `eval.headline_provider`). Local test runs come
  later; any setting change they need gets a new freeze tag.
- **Answer prompt candidate 1 adopted** on NVIDIA dev (correctly cited 0.0 → 0.521, paired CI 0.375 to 0.667;
  fabricated 0.333 → 0.095; refusal accuracy 1.0 → 1.0). The prompt is outside the section 6 settings, so this is
  logged as a deviation. It did not pass the rule on local (fabricated rate rose).
- **Judged answer correctness not run:** no judge stage in the runner; the README shows no judged number.
- Affected numbers: every test-split number in the README comes from runs made after these changes.

