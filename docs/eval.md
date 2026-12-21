# Evaluation log

Every tuning attempt on the dev split, adopted or not (plan 10.4, PREREGISTRATION 6), and every deviation (PREREGISTRATION 7). Numbers come from run records under `runs/` and the files in `docs/results/`.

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
