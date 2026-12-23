<p align="center">
  <img src="docs/media/banner.svg" alt="Footnote.ai: Nothing without a source" width="1280">
</p>

# Footnote.ai

**Nothing without a source.** A local-first assistant for German law PDFs that answers only in sentences it can show you on the page, and says so when your documents are silent.

[![CI](https://github.com/MarcoAyman/Footnote.ai/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB.svg)](pyproject.toml)

<p align="center">
  <a href="docs/media/footnote-demo.mp4">
    <img src="docs/media/footnote-demo.gif" alt="Walkthrough preview: a German question about § 573c BGB is answered locally with footnote 1, the glass box fills in stage by stage, and the footnote opens BGB page 178 with the quoted sentence marked" width="960">
  </a>
</p>

<p align="center"><sub>95 s walkthrough recorded from the live app on 127.0.0.1 (<a href="docs/media/footnote-demo.mp4">MP4</a>): the answer comes from the Local model (Ollama, qwen3.5:9b-16k), the § 242 StGB refusal from code.</sub></p>

![The workspace: a German question about a lease, answered with footnote 1. The footnote opens PDF page 2 of the lease with the quoted sentence marked; the glass box on the right shows the three search arms and the fused ranking.](docs/assets/workspace.png)

<sub>A real turn on the local 9B model: the synthetic sample lease and the BGB attached, one question, one verified footnote. The thread runs from the footnote to the marked sentence on the rendered page.</sub>

## What it does

- **Every sentence carries a footnote.** Ask in German or English. Each claim comes with a verbatim quote, the document, the PDF page and the § anchor (`§ 573c Abs. 1 Satz 1 BGB`). One click opens the page with the quote marked.
- **Code checks the quotes, and code refuses.** A quote that is not on the page, letter for letter, is cut before you see it. A question about a law that none of your documents holds or cites is refused before any search, and the stamp says why.
- **A glass box, not a black box.** Every stage shows its input, output and timing: the three search arms, the fused ranking, the exact request sent to the model, the raw reply, the checks and the session memory.
- **It stays on your machine.** PostgreSQL with pgvector in Docker, Ollama for embeddings and the answering model, AES-256-GCM at rest with one key per session. The NVIDIA API is an opt-in Cloud mode per session, never a silent fallback.

## Why this is hard

German statutes are cited down to §, Absatz, Satz and Nummer, and a lawyer checks every source. A paraphrase cannot be checked, so the answer has to quote. On page 178 of the BGB the same sentence ("Die Kündigung ist spätestens am dritten Werktag eines Kalendermonats zum Ablauf des übernächsten Monats zulässig.") stands word for word in § 573b Abs. 2, § 573c Abs. 1 and § 573d Abs. 2: a chunker that cuts by size cannot tell which rule it quotes. Long compounds such as *Kündigungsfrist* defeat plain keyword search, and a question about a *Mietwohnung* has to find text that says *Wohnraum*. And a wrong, confident answer costs a lawyer more than "not found".

## How it works

```mermaid
flowchart TB
  subgraph ING1["Ingest 1: read every page (worker, local)"]
    direction LR
    I0["I0 fetch + verify<br/>sha256 per file"] --> I1["I1 triage<br/>text · layout · OCR · skip"] --> I2["I2 convert<br/>char and word boxes"] --> I3["I3 normalise<br/>edit ledger"] --> I4["I4 tree + page map<br/>Buch › § › Abs. › Satz"]
  end
  subgraph ING2["Ingest 2: cut, describe, store"]
    direction LR
    I5["I5 chunk<br/>leaf = Absatz, parent = §"] --> I6["I6 metadata<br/>anchors, cited laws"] --> I7["I7 embed<br/>Qwen3, 1024-d, local"] --> I8["I8 encrypt + store<br/>AES-256-GCM"] --> I9["I9 atlas<br/>UMAP 2-D"]
  end
  subgraph FIND["Query 1: find the evidence"]
    direction LR
    Q0["Q0 intake"] --> Q1["Q1 rewrite<br/>follow-ups only"] --> Q2{"Q2 scope<br/>law held or cited?"}
    Q2 -- no --> R1["refused by code"]
    Q2 -- yes --> A1["anchor arm<br/>SQL on § columns"] & A2["BM25 arm<br/>in RAM"] & A3["dense arm<br/>exact pgvector"]
    A1 & A2 & A3 --> Q4{"Q4 fuse + grade<br/>weighted RRF"}
    Q4 -- none --> R2["refused by code"]
  end
  subgraph ANS["Query 2: answer and prove it"]
    direction LR
    Q5["Q5 select<br/>blocks S1..Sn"] --> Q6["Q6 prompt<br/>within the window"] --> Q7["Q7 generate<br/>Ollama or NVIDIA"] --> Q8["Q8 verify quotes<br/>in code"] --> Q9{"Q9 any quote<br/>survived?"}
    Q9 -- yes --> Q10["Q10 encrypt, store,<br/>update memory"]
    Q9 -- no --> R3["refused<br/>by model or verify"]
  end
  ING1 --> ING2
  ING2 -- index --> FIND
  FIND -- "grade ok or low" --> ANS
```

**Ingest (I0 to I9).** Each page is measured first (characters, printable share, word-likeness, image cover, columns) and takes one of four lanes: a born-digital page keeps a box for every character, layout pages go through Docling's layout model, scans through OCR in German and English. Normalisation strikes page furniture (the ministry header, "Seite 178 von 490") and records every edit with its source offsets, so a quote found later still maps to its exact place on the page. The tree runs from Buch down to § and Abs. (Rn. for decisions, clauses for contracts). Each Absatz becomes a leaf, the unit search finds; its § stays as the parent for context. Laws a document only *cites* go to `ref_laws`, never to its anchors.

**Three search arms, one ranking.** The anchor arm looks up § / Art. / Rn. / case numbers in SQL. BM25 runs in RAM with German and English Snowball stemmers. The dense arm runs an exact pgvector search over local Qwen3 embeddings. Each arm fails alone: exact references, rare words and paraphrases need different tools. Weighted reciprocal-rank fusion (RRF k = 30, picked by the pre-registered dev grid) makes one list in which every hit keeps the evidence of the arms that found it. Identical text is merged only within the same law and version.

**Quotes verified in code.** The model gets numbered blocks `[S1]..[Sn]` inside a fixed token budget and must answer in JSON that a schema constrains: citations come first, and every sentence names at least one block and quotes it. Then code, not the model, compares each quote with the stored leaf after normalising spaces and line-break hyphens. A quote needs six words or the whole leaf. Its offset gives the page, the character boxes give the highlight. One mismatch and the footnote is not printed: the sentence moves to "not from your documents".

**Refusal by code.** Four reasons, each shown on a stamp: `code:law_not_in_scope` (the question names a law no document in scope holds or cites; no search, no answer model), `code:no_evidence` (the best passages grade *none* after fusion), `model` (the passages were read and do not answer it) and `verify:none_backed` (no quote survived the check).

**Session memory at the 70% line.** Each session keeps its own turns and notes, encrypted with its key. After every complete answer the tracker projects the next request (system prompt + notes + earlier turns + the passage budget). When that reaches 70% of the model window (11,469 of 16,384 tokens locally), older answered turns become short notes (the question verbatim, the reply in at most 60 words) and the last two answered turns stay in full. A message is never cut. Estimates use the pinned Qwen tokenizer with a 1.1 safety factor and are checked against the provider's own `prompt_tokens` after every call.

**Encryption at rest.** A master key in `.env` wraps one data key per session plus one library key; the wrapped keys live in a SQLite keystore outside Postgres and its dumps. Text, titles, questions, answers, citations, notes, traces and uploaded PDFs are AES-256-GCM ciphertext with the table, column and row bound in. Postgres never sees a question or an answer in clear. The keyword index is never stored (a `tsvector` would hold the words in clear), so BM25 is built in RAM. Deleting a session destroys its key first, then its rows, files and caches.

**Local by default, NVIDIA as the opt-in cloud.** Sessions start as Local: `qwen3.5:9b` with a 16K window on Ollama, on one 12 GB laptop GPU. A session switched to Cloud sends that one turn's request (system prompt, notes, earlier turns, selected passages, question) to the NVIDIA API. Ingestion, embeddings and memory notes stay local in both modes, and a Local session never falls back to the cloud.

The API binds to loopback only and defends itself without a login: a Host allow-list against DNS rebinding, an Origin check, a required `X-Footnote-Client` header on every write, no CORS, size and type limits on uploads. The conventions are in [`docs/api/contract.md`](docs/api/contract.md).

## Results

The test set `de_v1` has 200 questions over the 100-document corpus: dev 60 for tuning, test 140 for the headline only. It was frozen and tagged before any tuning, its metrics are computed by a separate kit in `eval/tools/` that imports nothing from the system, and every metric below carries its n and a 95% bootstrap interval. This section is written by `make readme` from the files in [`docs/results/`](docs/results/); nothing in it is typed by hand.

<!-- numbers:start -->
<!-- generated by `make readme` (scripts/readme_numbers.py) from docs/results; do not edit -->

### Test split (headline)

| Metric | Cloud (NVIDIA API) · headline | Local (Ollama) |
|---|---:|---:|
| **MRR@10**, quote level (headline) | 0.658 (0.585–0.731, n = 112) | — |
| **Correctly cited** answers (headline) | 61.6% (52.7–70.5, 69 of 112) | — |
| **Refusal accuracy** (headline) | 96.4% (89.3–100.0, 27 of 28) | — |
| Recall@5 | 79.9% (72.3–86.6, 89 of 112) | — |
| Recall@10 | 87.9% (81.7–93.8, 98 of 112) | — |
| nDCG@10 | 0.709 (0.643–0.773, n = 112) | — |
| Exact citation, of answered | 80.2% (70.9–88.4, 69 of 86) | — |
| Fabricated-quote rate, share of raw citations (lower is better) | 5.6% (2.9–8.6, n = 87 answered) | — |
| False refusals (lower is better) | 23.2% (16.1–31.2, 26 of 112) | — |
| Refusal accuracy, U1 (law not in scope: by code) | 100.0% (100.0–100.0, 10 of 10) | — |
| Refusal accuracy, U2 + U3 (by grade or model) | 94.4% (83.3–100.0, 17 of 18) | — |

| Run | Cloud (NVIDIA API) | Local (Ollama) |
|---|---|---|
| Model | `nvidia/nemotron-3.5-super-vl-120b-a12b` | `qwen3.5:9b-16k` (pinned setting) |
| Headline run | `20261221-195949_eval-test_f68abb35` | — |
| All test runs | 3 runs, correctly cited 67–69 | — |
| Refusals by reason | code 10, grade 6, model 11, verify 0 | — |

Source: `web/public/data/results/latest.json`, exported from `docs/results/test_nvidia_20261221-195949_eval-test_f68abb35.json`, `docs/results/test_nvidia_20261221-201824_eval-test_a72f3f30.json`, `docs/results/test_nvidia_20261221-203701_eval-test_ee7ca339.json`.

### Dev split (tuning only, never a headline)

- Retrieval grid (8 settings, `docs/results/dev_arms.json`): chosen RRF k 30, weights anchor 1.0 / BM25 1.0 / dense 1.0; MRR@10 0.686 (0.580–0.790, n = 48) against 0.684 (0.576–0.787, n = 48) for the starting RRF k 60. Retrieval only, no model.
- Refusal threshold (`docs/results/dev_refusal_curve.json`): grade_low_min 0.61, retrieval-stage refusal accuracy 66.7% (8 of 12) at 2.1% false refusals (1 of 48).
- Last full dev run (`docs/results/dev_run.json`, `20261221-192850_eval-dev_d2f10aca`): provider nvidia, model `nvidia/nemotron-3.5-super-vl-120b-a12b`, 60 items, status valid (0.0% failed items; the limit is 5%).
  MRR@10 0.686 (0.580–0.790, n = 48); correctly cited 52.1% (37.5–66.7, 25 of 48); refusal accuracy 100.0% (100.0–100.0, 12 of 12); false refusals 22.9% (12.5–35.4, 11 of 48).

- Test items: LLM-drafted, reviewed with an AI coding assistant, code-checked; 0 of 40 human-checked ([`eval/LABELLING.md`](eval/LABELLING.md)).
- Pre-registration: [`eval/PREREGISTRATION.md`](eval/PREREGISTRATION.md). Test set frozen at tag `testset-de_v1-frozen` (commit `510c751`), `de_v1.lock` sha256 `8bb9c611d2a2…`.
- Tuning closed at tag `eval-freeze`: commit `42a36d3`. Headline provider (settings): Cloud (NVIDIA API).
- Test-split executions recorded in `eval/test_runs.jsonl`: 3.
- Every value is the point estimate with its 95% percentile-bootstrap interval (10,000 resamples) and its n. Tuning attempts and deviations are logged in [`docs/eval.md`](docs/eval.md).
<!-- numbers:end -->

## Why it is built this way

| Question | Answer |
|---|---|
| Why local-first? | Client files should not leave the machine. Sessions default to Local, and the whole system runs on one 12 GB laptop GPU. |
| Why verbatim quotes, checked by code? | A lawyer must be able to check a source in seconds, and a paraphrase cannot be checked. The model quotes; code decides whether the quote is really on the page. |
| Why §-aware chunking? | Laws are cited by § and Absatz. Cutting by size splits a rule from its exception, and the same sentence can stand in three sections of one page. |
| Why three arms and fusion? | Exact § lookups, rare words and paraphrases each fail alone. Fused, they cover each other. |
| Why refuse? | A refusal is a result with a reason, not an error. "Not found" is cheaper than a confident mistake. |
| Why memory per session? | One matter, one memory. Notes are keyed by session and encrypted with its key, so nothing crosses between matters. |
| Why a key per session? | A stolen database dump should be useless, and "delete" should mean gone: destroying the key makes every row it encrypted unreadable. |
| Why not pgcrypto? | The plaintext and the key would pass through SQL. Encryption happens in the Python process instead. |
| Why trust the numbers? | Pre-registered rules, a test set frozen before tuning, a scoring kit that shares no code with the system, every test run logged, and `make rescore` recomputes each metric byte for byte from its run record. |

## Screens

| | |
|---|---|
| ![Story page: the headline "Nothing without a source" above a footnoted quote from § 573c BGB, PDF page 178](docs/assets/story.png) | ![A question about § 242 StGB refused by code: the stamp reads "Nicht in Ihren Dokumenten", and the pipeline shows the search was never run](docs/assets/refusal.png) |
| **Story.** One sentence of the BGB followed through every stage. | **Refused by code.** The StGB is neither held nor cited in the session, so search never runs. |
| ![Architecture page: what runs on this machine and what may cross to the NVIDIA API, with the Local and Cloud switch](docs/assets/architecture.png) | ![Corpus page: the Paragraph Atlas, 28,296 leaves of the library on a 2-D map, coloured by document family](docs/assets/corpus.png) |
| **Architecture.** The trust boundary, with the same Local / Cloud switch as the workspace. | **Corpus.** The library and the Paragraph Atlas: every leaf on a 2-D map of its meaning. |

![Proof page: the headline measures of the median NVIDIA test run (MRR@10 0.658, correctly cited 61.6%, refusal accuracy 96.4%) with their intervals; the Local column shows "—"](docs/assets/proof.png)

<sub>**Proof.** The proof page reads the snapshot `make export` writes from the same results files as the table above: the median of the three NVIDIA test runs, with its 95% intervals. Further down it lists every test run, the provider pins and the dev retrieval grid. Local has no test run yet, so its cells show "—".</sub>

## Quick start

Requirements: Linux (the only tested host), Docker, [uv](https://docs.astral.sh/uv/) with Python 3.12, Node 24, [Ollama](https://ollama.com) on the same machine, `poppler-utils`, and a GPU with about 12 GB for the local model. An NVIDIA API key is optional (Cloud sessions and cloud eval runs only).

```bash
make env              # create .env: random Postgres passwords and master key, values never printed
make sync             # Python dependencies (core + ingest + dev)
make models           # pull the local models (chat, embeddings, test-set drafter), build the 16K chat tag
make tokenizer docling-models   # pinned tokenizer and Docling models, used offline
make up migrate       # PostgreSQL 17 + pgvector in Docker on 127.0.0.1, then the schema
make fetch-data DATASET_SRC=<folder with the extracted mirror>   # see "Corpus and licences"
make verify-data      # ok / drift / missing per file, against the manifest's sha256
make ingest-library   # build the index; a run record lands under runs/
make start            # database, API + worker (127.0.0.1:8040) and the console (http://127.0.0.1:5184); Ctrl-C stops all
```

`make dev` and `make web-dev` start the backend and the console separately, one terminal each.

In the workspace, press **Use the samples** (the BGB and the synthetic lease), ask *Mit welcher Frist kann der Mieter nach § 573c BGB kündigen?*, then click footnote 1. From the shell: `make ask Q="..."` asks the library without a session, and `make probe` shows which providers answer. To use Cloud sessions, put `NVIDIA_API_KEY` in `.env`. The Cloud model answers differently from the local one and often refuses § 573c questions (see "Honest limits").

Evaluation: `make tune` (the dev grid), `make eval SPLIT=dev PROVIDER=ollama`, `make rescore RUN=<run id>`, then `make readme` to rewrite the results section. Checks: `make test`, `make test-integration`, `make web-test`, `make web-check` and `make prepush` (secret scan, private-name gate, licence gate, public-text gate).

## Corpus and licences

The library is 100 PDFs: statutes, court decisions, administrative guidance, forms, tables, reports, rent indexes, contracts and terms, 90 in German and 10 in English, 6,883 pages. 97 are searchable: two handwritten scans and one file with personal data are kept out of search on purpose.

- **57 redistributable files** (official works under § 5 UrhG, EUR-Lex documents, two openly licensed scans) ship in the corpus mirror, the release `corpus-de-v1` on the [releases page](../../releases), with attribution in [`data/NOTICE.md`](data/NOTICE.md).
- **43 fetch-only files** are downloaded from their sources by `make fetch-data` and are never redistributed. Tracked files never carry their text: the test set points at them by file, page, offsets and a hash of the quote. A licence gate (`make licence-scan`) fails if any tracked file contains a 12-word window from one of them.
- Every file has its sha256, licence and source in [`data/manifest/corpus_de.csv`](data/manifest/corpus_de.csv). The two committed samples are the BGB and a synthetic lease with fictional parties ([`data/samples/`](data/samples/)).

The MIT licence covers the code only. The data is covered by `data/NOTICE.md`.

## Honest limits

- **Embedded instructions make it refuse.** A passage that contains instructions to the model makes it refuse the question rather than answer from the clean passages. It never follows the injected text, but the answer is lost.
- **The headline numbers are the cloud model's, not the local one's.** The pre-registration named local Ollama as the headline provider. It was changed to the NVIDIA API before any test run, and the change is recorded as a deviation ([`eval/PREREGISTRATION.md`](eval/PREREGISTRATION.md), section 8). Local test runs have not been made yet.
- **The local 9B model refuses too often.** With the original prompt it refused 29 of 48 answerable dev questions as not covered, although the gold quote was in its context for 26 of them. The adopted prompt raised its dev correctly-cited rate from 20.8% to 50.0%, but its fabricated-quote rate also rose (11.4% to 14.8%), so on local the change did not pass the tuning rule. Every attempt is in [`docs/eval.md`](docs/eval.md).
- **About one answerable question in four is still refused.** On the test split the cloud model refused 26 of 112 answerable questions (23.2% false refusals).
- **Cloud often refuses § 573c questions.** In a live check on sessions with the BGB and the synthetic lease, the Cloud model (`nvidia/nemotron-3.5-super-vl-120b-a12b`) with thinking off often refused § 573c questions, reading the section as a rule for landlords only: it answered 1 of 4 asks of the notice-period question and 5 of 11 asks across four questions. With thinking on it answered 2 of 2, with verified citations. Identical requests at temperature 0 and a fixed seed did not always give the same reply.
- **Compounds still hurt keyword search.** There is no compound splitter: a question that says *Frist* can miss a § that says *Kündigungsfrist* in BM25, and then rests on the dense arm.
- **Encryption protects data at rest, not a running machine.** Someone with the running host, its `.env` and the keystore can read everything; so can anyone who reads process memory or unencrypted swap.
- **Some data is in clear on purpose.** Embedding vectors (text can be partly recovered from vectors), anchors, page numbers, families, sizes and timestamps. pgvector can only compare vectors it can read.
- **Keystore journal residue.** The keystore uses SQLite's rollback journal. When a session is deleted, the page holding its wrapped key is copied into the journal, and the journal is unlinked, not zeroed (`secure_delete` covers the main file only). Old copies of `data/keystore/` also keep deleted keys alive; the keystore is meant to be left out of backups.
- **Cloud mode sends text off the machine.** One turn's prompt, notes, earlier turns and selected passages go to the NVIDIA API. Its 131,072-token window is assumed, not measured.
- **The test set is LLM-drafted.** Items were drafted by a model of a third family, reviewed with an AI coding assistant against code checks, an independent BM25 baseline and the page text, and checked by code. No lawyer wrote or checked them; the human-checked count is in the results section. No judge model ran, so no judged answer-correctness number is reported.
- **Not every repro level ran.** The three test runs were made, but three repeat ingests, repeat local runs and a run from a clean clone were not, and there is no repro command for them yet. The redistributable-slice run (`eval run --slice`) is not built yet either.
- **Run records stay local.** They hold passage text from fetch-only PDFs, so they are not published. `make rescore` recomputes every metric byte for byte from a run record (checked for the three test runs), but only on the machine that holds the records; the repository carries the per-run metrics in `docs/results/`.
- **The published test files are cut copies.** The frozen split files stay local, because 55 gold excerpts quote fetch-only PDFs. [`eval/testset/de_v1_public/`](eval/testset/de_v1_public/) holds the same lines with those excerpts cut to their first words. `uv run python scripts/split_public.py verify` rebuilds them from the fetched PDFs and checks both files against the frozen lock hash.
- **One host, one OS.** The app runs on the host (no app image), has been tested on Linux only and needs Ollama on the same machine.

## Repository layout

```
src/footnote/      Python package
  ingest/            I0-I9: triage, convert, normalise, tree, chunk, metadata, embed, store, atlas
  retrieve/          anchors and scope, the three arms, fusion and grading
  answer/            prompt, schema-bound generation, quote verification, refusal
  memory/            tracker, notes and compaction
  crypto/            key chain, AES-256-GCM, keystore
  api/  worker/      FastAPI routes and the job worker
  llm/               Ollama and NVIDIA clients, probe
  evalrun/  runs/    eval runner and stage records
web/               React + Vite + TypeScript console: story, workspace, proof, architecture, corpus
eval/              pre-registration, labelling notes, frozen test-set lock, the independent scoring kit (tools/)
config/            settings.yaml (every tunable number), prompts, schemas, chunking rules, lexicon
data/              corpus manifest, profile, NOTICE, the two samples (the corpus itself is fetched)
db/  infra/        migrations, Docker Compose for Postgres, .env setup
docs/              API contract, eval log, results files, README assets
scripts/           data fetch and mirror, public-safety gates, this README's numbers
tests/             unit, golden, memory, crypto, security, integration and live tests
```

## License

Code: [MIT](LICENSE). Data: per file, see [`data/NOTICE.md`](data/NOTICE.md).
