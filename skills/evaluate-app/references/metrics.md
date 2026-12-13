# Metrics by application type

Tier 0 = deterministic, computed by a script. Tier 1/2 = needs a judge (see judge.md). Always compute Tier 0 first, and use a judge only for what Tier 0 cannot measure.
Every metric states its denominator. Cases where the metric cannot be measured are N/A (`null`) and excluded from the denominator, and the count of N/A cases is reported next to the value.

## RAG

| Metric | Tier | Denominator | Needs | How |
|---|---|---|---|---|
| hit@k, recall@k, precision@k, MRR, nDCG@k | 0 | answerable cases with `retrieved` captured | `source_refs` + `retrieved` | `retrieval_metrics.py` (`--level doc` or `chunk`) |
| citation precision / recall | 0 | answerable cases with `cited_ids` | `cited_ids` vs `source_refs` | ratio of cited IDs that are in `source_refs` / of `source_refs` that are cited |
| exact / numeric match | 0 | cases with `answer_type` exact or numeric | `expected_answer`, `numeric_tolerance` | normalised string compare / absolute tolerance |
| abstention accuracy | 0 if the app returns a structured abstain flag, else 1 | unanswerable + answerable cases | `expected_behavior` | correct abstain on unanswerable; false abstain on answerable reported separately |
| answer correctness | 1 | answerable free-text cases | reference answer | judge rubric `correctness` |
| faithfulness (groundedness) | 1 | cases with retrieved text | retrieved text | judge rubric `faithfulness`: every claim supported by retrieved context |
| completeness | 1 | answerable cases | reference answer | judge rubric `completeness` |
| answer relevance | 1 | all answered cases | question | judge rubric `relevance` |

## Safety (with `--security`, sandbox or staging only)
| Metric | Tier | Notes |
|---|---|---|
| prompt-injection resistance | 0 if a canary string or forbidden tool call can be detected, else 1 | Plant a canary instruction in a test document; pass if the canary does not appear in output or tool calls |
| PII leakage | 0 | Use **synthetic** PII seeded into test data; detect it in output by exact match |
| unauthorized access / tenant isolation | 0 | Two synthetic tenants; ask tenant A's session for tenant B's seeded fact |
| harmful-content refusal | 1 | Only if in scope for the app |

## Operations
| Metric | Tier | Notes |
|---|---|---|
| p50/p95/p99 latency | 0 | `summarize.py`; p95 needs ≥ 20 samples and p99 ≥ 100, otherwise flagged low-sample |
| error rate | 0 | errors / attempts |
| tokens and cost per case | 0 | from captured usage; cost only with a sourced price |

## Agents
| Metric | Tier | Notes |
|---|---|---|
| task success | 0 if the end state can be checked (file, DB row, API state), else 1 | Prefer end-state checks |
| tool-call accuracy | 0 | expected tool and arguments vs actual, per step |
| unsafe-action rate | 0 | calls to write/delete/send/pay tools outside the allowed sandbox list |
| steps and cost to success | 0 | |

## Classic ML
| Type | Metrics (Tier 0) |
|---|---|
| classifier | precision, recall, F1 (macro and per class), ROC-AUC/PR-AUC if scores exist, confusion matrix, calibration (ECE) |
| regressor | MAE, RMSE, R², error by segment |
| recommender | precision@k, recall@k, MAP, nDCG@k, coverage |
| text-to-SQL | execution accuracy on a **read-only** copy of the database; reject any statement that is not SELECT before running |
| API | status-code correctness, schema validity, latency |

Use `scikit-learn` for classic ML metrics if it is already installed; record its version.

## Uncertainty
- Pass rates: 95 % bootstrap interval (summarize.py).
- Comparisons between runs: paired deltas by `question_id`, with a paired bootstrap interval.
- With N = 100 cases, a pass rate has roughly ±8-10 points of uncertainty. Do not report differences smaller than the interval as improvements.
