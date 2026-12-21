# How `de_v1` was labelled

**Honest caveat.** Every item was drafted by an LLM and reviewed by the builder, who was itself model-assisted
(an AI coding agent working from code checks, the independent BM25 baseline and the page text). No lawyer wrote or
checked these items. Marco checks a stratified subset of 40 test items (`eval/labels/human_subset.csv`) at his own
pace; until he has, the README says "LLM-drafted, builder-reviewed; 0 of 40 human-checked", and afterwards
"k of 40". His fixes never edit the split files: they go to `eval/errata_de_v1.md`. No inter-rater kappa is
claimed.

## 1. Drafter (plan 7.4: neither Qwen nor NVIDIA)

At P3 start the NVIDIA catalogue was searched for a third-family chat model. Candidates tried with one German
drafting prompt each: `google/gemma-3-12b-it` (not available to this account, 404), `minimaxai/minimax-m3.1-flash`,
`stepfun-ai/step-5-preview`, `moonshotai/kimi-k3.1-pro`, `z-ai/glm-5.3-flash` (no reply within 150 s). None
answered, so the fallback named in the plan was used:

| Field | Value |
|---|---|
| Model | local Ollama `gemma4:12b-it-qat-32k` (family Gemma) |
| Digest | `sha256:3d31319241cf3d67d5fdab6e3da226049c5623204b2dba9a06b13ec93c4a8205` |
| API | Ollama native `/api/chat`, reply constrained by a JSON schema |
| Settings | temperature 0, seed 7, `num_predict` 1200, thinking off, page text capped at 9,000 characters |
| Prompt | `config/prompts/draft.yaml` (system prompt + one instruction per type) |
| Code | `eval/tools/draft.py` (`tasks`, `supplement`, `run`, `check`, `apply-review`, `check-u`) |
| Item field | `drafted_by = ollama:gemma4:12b-it-qat-32k@3d31319241cf` |

Consequence for the judge: a Gemma judge never qualifies (`eval/PREREGISTRATION.md`, section 5). Neither answerer
is the drafter, so the README's "answerer = drafter" flag does not apply.

## 2. Frame and sampling (plan 10.2 steps 1–2)

- Pages with a `pdftotext` text layer in searchable corpus documents. Out of the frame: C08 and C20 (handwriting,
  unsearchable), B18, B32 and B33 (digitised historic scans with OCR layers), and the four documents with personal
  data, B28, B29, A20 and A21, excluded **whole** (stricter than the plan's "PII pages") and never sent to the
  drafter.
- Gold pages sampled stratified by document family and item type, seed 20261221 (`draft.py tasks`), table pages
  for A3 read in `pdftotext -layout` mode. A supplement round (`draft.py supplement`, same seed scheme) topped up
  types that the first review left short.
- U1/U2/U3 seeds were written by the builder (laws outside the corpus, in-domain topics the corpus does not cover,
  false premises naming units that do not exist); the drafter only phrased them.
- A6 and A5 hold the English questions (18 of 200: 16 A6, 2 A5); the other A6 items ask in German about the
  English-language documents.

## 3. Drafting run

270 tasks (264 first round + 6 supplement), drafted sequentially on the local GPU (one local model at a time):
about 22 minutes wall clock (1,309 s + 32 s). Raw replies are kept in `eval/private/de_v1/drafts_raw.jsonl`.

## 4. Code checks (plan 10.2 step 4, every draft)

`draft.py check` → `eval/tools/items.py`:

- the gold quote is verbatim on the stated page: `squash(quote)` is a substring of `squash(page text)` where page
  text is `pdftotext` output for that page, normalised by `eval/tools/text.py`; the canonical quote, its offsets
  and `quote_sha256` come from that match;
- the anchor matches the gold page (`eval/tools/anchor_regex.py`);
- schema valid; quote of 8 to 60 words; A2 questions name no anchor and share at most 50% of content words with
  the passage.

First pass: **210 of 270 drafts passed (77.8%)**. Failures (a draft can have several): quote outside 8–60 words
(28 quotes), quote not verbatim on the page (23, plus 3 second quotes of multi-page items), A2 content-word share
above 50% (11), A2 question naming an anchor (4).

## 5. Builder review (plan 10.2 step 5)

Every draft was reviewed in id order, in batches of 25, against its page text: answerable from the gold page
alone, natural professional wording, other answering pages (BM25 baseline suggestions → `alt_gold`). Decisions are
recorded per item in `eval/private/de_v1/review.yaml` and re-checked by code (`draft.py apply-review`).

| Decision | Items | Typical reasons |
|---|---:|---|
| keep | 137 | accepted unchanged |
| fix | 92 | quote trimmed or extended to 8–60 words or cut before a footnote marker; wording; anchor or section corrected; A2 re-paraphrased; invented source, page or date references removed; reference answer corrected; 3 items reworded so that no question or public reference answer repeats 12 consecutive words of a fetch-only document (the `make licence-scan` window) |
| drop | 41 | quote not on the stated page (11); quote too short or trivia (contents-page numbers, headings, form values, contact details); not a professional question; table value mislabelled as A2; one quote naming a private person; 2 U2 items partly answerable; 1 U3 whose "absent" unit occurs in the document |

After review: 229 items, all passing the code checks again. 5 of the final items carry `alt_gold`.

## 6. Unanswerable checks (plan 10.2 step 6)

`draft.py check-u` (results in `eval/private/de_v1/u_checks.json`):

- U1: 18 candidate laws, each with **zero** `pdftotext` hits for its abbreviation and full name across all 100
  PDFs.
- U3: 9 seeded absent units checked by grep on their document; one was found (dropped, above).
- U2 and U3: the top 20 pages of the independent BM25 baseline (`eval/tools/baseline_bm25.py`) were reviewed for
  each item; 2 U2 items were dropped as partly answerable.

Wording used everywhere: "not found by grep and top-20 baseline review", not "proven absent".

## 7. Group split and selection (plan 10.1, 10.3)

`eval/tools/group_split.py build` (seed 20261221):

- keys per item: every `(file, page)` of gold and alt_gold (near-duplicate pages merged by MinHash, Jaccard
  ≥ 0.5), every `(law, unit)` of the gold anchors and of anchors with an explicit law in the question, and
  `law:<abbr>` for U1 (so U1 laws in test are disjoint from dev);
- twins and versions are one group: A01+A14, A11+A19, B06+B07 (literal reading of the plan: any item touching
  either twin gets the pair's key). This makes one 17-item group (BGB and its English translation, with most version
  traps) and one 5-item group; both go to test;
- groups holding an A5 item, and groups larger than 3 items, go to test; the rest are shuffled and fill the dev
  quotas; test is trimmed to its quotas. Items only leave the pool; no group straddles the splits.

229 reviewed items → **200 final** (29 left out by the quotas: A1 5, A2 3, A3 4, A4 1, A5 3, A6 4, U1 4, U2 3,
U3 2). 180 groups, disjoint between dev and test (`group_split verify`). Counts per split and type:
`eval/PREREGISTRATION.md`, section 2, and `eval/testset/de_v1.lock`.

## 8. Public-text rule (plan 12.3)

The split files carry, per gold entry, `file`, `pages`, `anchor`, `char_start`/`char_end` (offsets into the
normalised page text), `quote_sha256` and an `excerpt` of at most 200 characters, never the full quote.
`reference_answer` appears in the split files only when every gold and alt_gold document is redistributable
(107 items); the rest live only in git-ignored `eval/private/`. Anyone with the same PDF bytes rebuilds every gold
quote with `uv run python -m eval.tools.hydrate` (offsets + hash; exits non-zero on any mismatch). In
`human_subset.csv`, excerpts of fetch-only documents are cut to 10 words, below the 12-word window of
`make licence-scan`. Before the freeze every split line was also scanned the way `make licence-scan` will see it
once the split files are tracked (excerpts stripped): no 12-word window from a fetch-only document remains.

## 9. Human subset (plan 10.2 step 7)

`eval/labels/human_subset.csv`: 40 test items, stratified by type with largest-remainder allocation and a seeded
sample (`group_split.py human-subset`): A1 6, A2 12, A3 4, A4 4, A5 2, A6 4, U1 3, U2 4, U3 1. Columns for Marco:
`verdict` (ok / wrong-gold / not-answerable / other-pages) and `note`. Results are reported separately as the
code-checked metrics on the checked subset.
