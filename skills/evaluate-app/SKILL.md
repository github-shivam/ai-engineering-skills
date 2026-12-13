---
name: evaluate-app
description: Evaluate a RAG system, AI agent or ML model with a source-grounded golden dataset, real executions and deterministic plus judged metrics (retrieval, correctness, faithfulness, safety, latency, cost), and report PASS / FAIL / INCOMPLETE against thresholds the user approved. Use when asked to evaluate, benchmark, compare variants of, or regression-test an AI/ML application. Not for ordinary unit or integration tests, load testing, or deployment (devsecops).
metadata:
  version: "1.3.0"
  max-authority: "L2; L3 only for an approved remote judge or endpoint within budget"
---

# evaluate-app

Measure an AI/ML application honestly: real runs, grounded references, deterministic metrics first, calibrated judges second, uncertainty on every number, and thresholds set by a human before the results are seen.

## Before anything else
These skills are installed once for the user and called from any repository. Do this setup every run:
1. Read `references/safety-contract.md` in this skill's folder, including section 11 (global use).
2. Resolve `SKILL_DIR` as an absolute path: `${CLAUDE_SKILL_DIR}` if it was replaced with a real path, otherwise the directory containing this SKILL.md. It must be under the user's home skills folder, not inside the project (section 11). Never run a script by a relative path. Pick `PY`: `python3`, else `python`, else `py -3` on Windows.
3. Preflight: `$PY "$SKILL_DIR/scripts/preflight.py" "<project>" --skill evaluate-app`. Apply section 11 to its `scope` output (stop reasons, lookalike skills, subfolder of a larger repository) before going further.
4. Run folder: `$PY "$SKILL_DIR/scripts/run_dir.py" new --skill evaluate-app --project "<project>"`. Call the printed `run_dir` `RUN`. Save the preflight output as `RUN/preflight.json` and start `RUN/run-log.jsonl`. All logs, scanner output and scratch files go in `RUN`, never in the project.

## Inputs
| Input | Default | Meaning |
|---|---|---|
| `--type rag\|agent\|classifier\|regressor\|recommender\|text-to-sql\|api` | detected | App type; decides metrics (`references/metrics.md`) |
| `--questions N` | 100 (from config) | Golden cases to generate (RAG/agent) |
| `--dataset-only` | off | Stop after the dataset and its review sheet |
| `--report-only` | off | Recompute metrics and report from recorded results; run nothing |
| `--regression RUN_ID` | none | Compare against a recorded baseline run |
| `--benchmark` | off | Compare the variants listed in config, on the tuning split only |
| `--optimize` | off | Suggest and test changes on the tuning split only. Never edits app code unless the user asks |
| `--security` | off | Add the adversarial and isolation cases (sandbox or staging only) |
| `--performance` | off | Latency percentiles at low concurrency. Not a load test |
| `--trust own` | untrusted | Lifts the sandbox requirement for running the app |

## Files
Evaluation data belongs to the project, so it lives in `<project>/evaluation/` (private parts git-ignored). Run logs live in `RUN` like every other skill. `<run_id>` below is the `run_id` printed by `run_dir.py`, so project data and logs line up.
```
config.yaml                       # human-owned: thresholds, judge, budget, data classification
runner.py, judge.py               # copied from $SKILL_DIR/assets; the user may adapt field mappings
.gitignore                        # copied from assets/; keeps private data out of git
datasets/<version>/tuning.jsonl
datasets/<version>/heldout.jsonl
datasets/<version>/manifest.json  # counts, sha256 of each file, generator, status: provisional|reviewed
datasets/<version>/review_sheet.csv
datasets/<version>/review.jsonl   # human decisions
runs/<run_id>/results.jsonl       # private: raw responses, traces
runs/<run_id>/judge-<model>-<metric>.jsonl
runs/<run_id>/graded.jsonl        # results + per-metric verdicts + passed
runs/<run_id>/summary.json
baselines/<run_id>.json           # summary only, no raw data
regression/                       # publishable subset (only with user approval; see Phase 6)
reports/<run_id>.md
```

## Phase 0 — Configuration gate
If `evaluation/config.yaml` is missing: copy `$SKILL_DIR/references/config.example.yaml` there, copy `$SKILL_DIR/assets/evaluation.gitignore` to `evaluation/.gitignore`, explain the fields, and **stop**. The user must fill in at least: `data_classification`, `app.target`, `thresholds`, `judge`, `budget.max_usd`.

Rules taken from config:
- `data_classification: confidential` → only judges with `provider: local`. Remote judge listed → stop and say why.
- `app.target: production` → refuse. Evaluation runs against `local` or `staging`.
- No thresholds → you may run, but the verdict is capped at `INCOMPLETE`.
- **Your own model sees what you read.** Generating questions means reading the corpus, which sends it to the model provider behind this agent. For `data_classification: confidential`, before opening any source document, ask the user to confirm that this agent and its provider are approved for this data, and record the answer. If they are not, stop: the user can generate the dataset with a local model and use `--report-only` style runs, or provide the dataset themselves.

## Phase 1 — Inventory (L0)
From `RUN/preflight.json` and the code, identify: app interface (HTTP endpoint, CLI, Python entrypoint, existing test adapter), the source corpus and its document IDs, existing traces and tests, the generator model and its family (needed for the judge rule). Missing corpus → RAG dataset generation is blocked. Missing interface → execution is blocked. Say so; do not work around it.

## Phase 2 — Golden dataset (L1)
Skip for `--report-only`, or if a reviewed dataset version already exists and the user did not ask for a new one.

1. Generate N cases **from the original sources**, never from the app's own outputs. Fields and enums: `references/dataset-schema.json`.
2. Stratify by document/topic, difficulty and category (`factual, multi_hop, cross_document, numerical, paraphrase, unanswerable, ambiguous, adversarial, conversation`). Include each category the app could plausibly face; record which were left out and why.
3. Answerable cases cite `source_refs` (doc ID plus page or span). Unanswerable cases set `answerable: false`, `expected_behavior: abstain` and a `corpus_scope_note` explaining why the corpus cannot answer it. Never invent references.
4. Split: stratified `tuning` / `heldout` per `config.dataset.split` (default 40/60). Write both files and `manifest.json` with each file's sha256 (`$PY "$SKILL_DIR/scripts/hash_tree.py" <files>`). Status `provisional`.
5. Validate: `$PY "$SKILL_DIR/scripts/validate_dataset.py" datasets/<v>/tuning.jsonl datasets/<v>/heldout.jsonl --corpus-ids <ids.txt>`. Fix every error it reports.
6. **Human review checkpoint.** Write `review_sheet.csv` with: every `critical` case, plus a random sample of max(20, 20%) of the rest (fixed seed, recorded). Columns: question_id, question, expected_answer, source_refs, decision (`accept|fix|reject`), reviewer, note. **Stop** and ask the user to review. When they return the decisions, record them in `review.jsonl`, apply fixes, and set the manifest status to `reviewed`. Until it is reviewed, no final verdict can be better than `INCOMPLETE`.

**Held-out isolation.** After writing `heldout.jsonl`, do not open or quote it again in this session. Hand its path to the runner and scripts; read only aggregates and case IDs. Final held-out scoring for `--optimize` or `--benchmark` runs in a fresh session or subagent that did not see tuning-time changes.

`--dataset-only` stops here.

## Phase 3 — Cost and budget gate (L0)
Estimate: cases × attempts × (app calls + judge calls per metric) × price per call. Price per call comes from `config.budget.price_assumptions` (user-supplied) or an official pricing page with URL and date. If the estimate exceeds `budget.max_usd`, or prices are unknown and a remote paid service is involved, stop and ask. Record the estimate.

## Phase 4 — Execute (L2; L3 for remote endpoints)
- Copy `$SKILL_DIR/assets/runner.py` to `evaluation/runner.py` (L1; if it exists and differs, write `.proposed`). Run the real app through it, for example:
  `$PY evaluation/runner.py --dataset evaluation/datasets/<v>/tuning.jsonl --out evaluation/runs/<run_id>/results.jsonl --run-id <run_id> --mode cli --command "<app command with {question}>" --attempts <config.runs.attempts> --timeout <config.runs.timeout_s> --concurrency <config.runs.concurrency> [--response-field ... --retrieved-field ... --citations-field ... --usage-field ...]`
  or `--mode http --url <local or staging URL>` (`--allow-host <host>` only for the staging host in config). The runner never prints questions or answers, never overwrites results (`--resume` continues), and records errors instead of responses.
- Use the test account in config; never production user data. Tokens for the app go in environment variables passed with `--header-env`.
- Untrusted mode: run the app inside the sandbox (safety contract, section 3). If it needs network to reach its own model API, use a separate container with network and no host credentials, and record this.
- `config.runs.attempts` per case (default 3 for generative apps, 1 for deterministic models), with a timeout per call and at most `config.runs.concurrency` parallel calls.
- Capture per attempt (`references/results-schema.json`): response, retrieved chunk IDs with ranks and scores, cited IDs, latency, tokens, cost, error, model and config versions.
- An error is recorded in `error`. It is never replaced by a made-up response.
- Agent apps: tools that write, delete, send or pay must point at sandbox resources. If that cannot be guaranteed, skip those cases and mark them `skipped`.

## Phase 5 — Score
Follow `references/metrics.md` for which metrics apply, and `references/judge.md` for anything judged.

Let `RES = evaluation/runs/<run_id>/results.jsonl` and `D = evaluation/datasets/<v>/<split>.jsonl`.

1. **Tier 0, deterministic, first.** Retrieval: `$PY "$SKILL_DIR/scripts/retrieval_metrics.py" --dataset D --results RES --k 1 3 5 10 --per-case evaluation/runs/<run_id>/retrieval.jsonl`. Exact/numeric answers: `--match exact|numeric` in step 4. Classic ML metrics with the project's own libraries.
2. **Tier 1/2, judged.** Only for metrics Tier 0 cannot measure. Copy `$SKILL_DIR/assets/judge.py` to `evaluation/judge.py`, then per metric and per judge in config:
   `$PY evaluation/judge.py --dataset D --results RES --metric <correctness|faithfulness|completeness|relevance|abstention> --base-url <judge endpoint> --model <pinned model id> --classification <config.data_classification> --app-model-family <family> --judge-model-family <family> --out evaluation/runs/<run_id>/judge-<model>-<metric>.jsonl [--api-key-env <ENV>]`
   It enforces: temperature 0, untrusted-data wrapping, JSON-only replies (else `ungraded`), local/private endpoints for confidential data, no same-family judge. Rubric details: `references/judge.md`.
3. **Panel.** With `judge.mode: panel`: run step 2 for each judge, then `$PY "$SKILL_DIR/scripts/agreement.py" panel <judge files...> --out evaluation/runs/<run_id>/panel-<metric>.jsonl`. Send `send_to_human_review` cases to the review sheet.
4. **Grades.** `$PY "$SKILL_DIR/scripts/apply_grades.py" --results RES --out evaluation/runs/<run_id>/graded.jsonl --labels <judge or panel file>:<passing labels> [...] --dataset D [--match exact|numeric] [--abstention <abstention judge file>]`. It sets `passed` per attempt: an app error fails, a missing grade leaves it ungraded.
5. **Calibration.** Judge attempt 1 of at least `calibration.min_human_labels` cases (`judge.py ... --attempt 1`), have a human label the same cases blind, then `$PY "$SKILL_DIR/scripts/agreement.py" kappa --a <judge file> --b <human file> --min-kappa <config> --min-n <config>`. Not `calibrated` → judged metrics are marked `uncalibrated` and the verdict is capped at `INCOMPLETE`.
6. Missing evidence for a metric = `null` (N/A). Never 0, never pass.

## Phase 6 — Aggregate, compare, report (L1)
- `$PY "$SKILL_DIR/scripts/summarize.py" evaluation/runs/<run_id>/graded.jsonl --thresholds evaluation/thresholds.json [--baseline evaluation/baselines/<id>.json] [--attempt-policy all] --out evaluation/runs/<run_id>/summary.json`. Write `thresholds.json` from `config.thresholds` first. Check any `thresholds_for_agent` (for example `recall_at_5_min`) against the retrieval output yourself and say so. It reports pass rate with a 95 % bootstrap interval, error rate, ungraded rate, latency percentiles with sample-size warnings, and paired regression deltas.
- Verdict:
  - `PASS`: dataset `reviewed`, judges calibrated (or no judged metrics), every threshold met, no schema errors.
  - `FAIL`: any threshold missed.
  - `INCOMPLETE`: otherwise.
- `reports/<run_id>.md`: verdict and why; per-metric table with n, value and interval; per-category breakdown; top failure patterns with case IDs and trace evidence; cost and latency; what was not measured.
- Baselines: copy `summary.json` to `evaluation/baselines/<run_id>.json` (it holds outcomes per question ID, no text). Never overwrite an existing baseline file.
- `regression/`: only if the user approves and `data_classification` is `public` (or the cases are synthetic with no private text). Copy the approved subset of tuning cases there. devsecops uses this folder for CI gates.

## `--benchmark` and `--optimize`
Only on the tuning split. Change one factor at a time, same seed, same attempts, and compare with paired deltas and intervals. Diagnose failures from traces. Present proposed app changes as diffs. Held-out scoring happens once, at the end, under held-out isolation.

## Never
- Fabricate responses, scores, references, prices or human reviews.
- Send data to a judge or endpoint not allowed by `config.yaml`.
- Run against production, or run destructive agent tools outside a sandbox.
- Publish or commit `evaluation/runs/`, held-out data, or anything `evaluation/.gitignore` excludes.
- Use the app's own model as its only judge (`judge.forbid_same_family_as_app`).
