---
name: devsecops
description: Plan and generate secure deployment assets for an existing application - cloud recommendation with evidence, Dockerfile, Terraform per environment, GitHub Actions CI/CD with OIDC, runbook - and validate them locally. Never deploys and never pushes. Use when asked to containerize an app, choose AWS/GCP/Azure, write Terraform or CI/CD, or audit existing IaC and workflows for security and cost. Container workloads only. Not for deploying (devsecops-deploy), publishing to GitHub (github-ready), AI quality evaluation (evaluate-app), static websites, data pipelines or notebooks.
metadata:
  version: "1.3.0"
  max-authority: "L2 (L1 writes; never L3)"
---

# devsecops

Turn evidence about an application into deployment assets that pass local validation. Planning and generation only. The agent never applies infrastructure and never pushes.

## Before anything else
These skills are installed once for the user and called from any repository. Do this setup every run:
1. Read `references/safety-contract.md` in this skill's folder, including section 11 (global use).
2. Resolve `SKILL_DIR` as an absolute path: `${CLAUDE_SKILL_DIR}` if it was replaced with a real path, otherwise the directory containing this SKILL.md. It must be under the user's home skills folder, not inside the project (section 11). Never run a script by a relative path. Pick `PY`: `python3`, else `python`, else `py -3` on Windows.
3. Preflight: `$PY "$SKILL_DIR/scripts/preflight.py" "<project>" --skill devsecops`. Apply section 11 to its `scope` output (stop reasons, lookalike skills, subfolder of a larger repository) before going further.
4. Run folder: `$PY "$SKILL_DIR/scripts/run_dir.py" new --skill devsecops --project "<project>"`. Call the printed `run_dir` `RUN`. Save the preflight output as `RUN/preflight.json` and start `RUN/run-log.jsonl`. All logs, scanner output and scratch files go in `RUN`, never in the project.
5. Terraform working data outside the project: for each env, `$PY "$SKILL_DIR/scripts/run_dir.py" state --project "<project>" --name tfdata-validate-<env>` and set `TF_DATA_DIR` to it for that env's validation commands. No `.terraform/` folder is created in the project.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `--cloud auto\|aws\|gcp\|azure` | `auto` | Target cloud. An explicit choice is honoured; incompatibilities are reported |
| `--compute auto\|ecs-fargate\|lambda\|ecs-ec2\|eks\|cloud-run\|gke-autopilot\|container-apps\|app-service\|aks` | `auto` | Where the app runs. `auto` = chosen from evidence (defaults: AWS `ecs-fargate`, GCP `cloud-run`, Azure `container-apps`). Values and fit: `references/terraform.md`, "Compute values" |
| `--arch amd64\|arm64` | `amd64` | CPU architecture of the image and the platform. `arm64` is often cheaper on AWS (Graviton) but every dependency must support it |
| `--compare-clouds` | off | Produce the full three-cloud comparison even when `--cloud` is set |
| `--env dev[,stage,prod]` | `dev` | Environments to generate. `stage`/`prod` are generated **disabled** (see Step 5) |
| `--ci-cd` | off | Only generate or update GitHub Actions; skip Docker and Terraform |
| `--audit` | off | Review existing Dockerfiles, IaC and workflows. Writes only the report |
| `--cost-optimize` | off | Like `--audit`, focused on cost: idle resources, sizing, missing budgets and tags |
| `--dry-run` | off | Do all analysis, list every file that would be written with its diff, write nothing |
| `--trust own` | untrusted | Lifts the sandbox requirement for validation steps that execute code |

## Output layout (L1)

Write only these paths. If a file exists and differs, write `<file>.proposed` and show the diff. Never overwrite.

```
Dockerfile, .dockerignore
infra/terraform/bootstrap/{main.tf,variables.tf,outputs.tf,versions.tf}
infra/terraform/modules/<component>/...
infra/terraform/envs/<env>/{main.tf,variables.tf,outputs.tf,backend.tf,versions.tf,<env>.example.tfvars}   # never <env>.tfvars or backend.<env>.hcl
.github/workflows/ci.yml
.github/workflows/deploy-<env>.yml
.gitignore entries for .terraform/, *.tfstate*, *.tfvars (except *.example.tfvars), backend.*.hcl, tfplan*  (proposed, never rewritten)
docs/deploy/RUNBOOK.md
docs/deploy/ARCHITECTURE.md
```

## Procedure

### Step 1 — Inventory (L0)
Use `RUN/preflight.json`. If `scope.subfolder_of_git_repo` is true, generate assets for this folder only and say so; do not touch sibling services.

### Step 2 — Requirements from evidence (L0)
Read the code, not just the manifests. Produce a requirements table where every row has evidence (`path:line`) and a confidence (`high` = seen in active code, `medium` = config or docs, `low` = inferred):

runtime and version · entrypoint and port · stateless or stateful · data stores · queues/caches · object storage · outbound integrations · secrets needed (names only) · GPU/accelerators · expected traffic (ask if unknown) · data residency and compliance hints · existing IaC/CI to preserve.

Also record, with evidence:
- **Required secrets**: one row per secret the app reads (environment variable or config key name, never a value). They become secret-manager entries in Terraform and `secret_ids` in its outputs; the user sets the values.
- **Migrations**: the migration tool and command if one exists (Alembic, Django migrations, Prisma, Flyway, Liquibase, Rails, Knex, golang-migrate, EF Core, …), or `none`. Every migration must be backward compatible with the currently running version (expand, then contract in a later release). Say this in the runbook.
- **Not in scope**: a second deployable service in the same repo (only the main one is generated; say so), static sites, scheduled data pipelines, notebooks.

An SDK import proves an integration, not where the app must be hosted. A dependency that is never imported is reported as unused, not as a requirement.

If a requirement that changes the design is unknown (traffic, data residency, regulated data), ask the user before Step 3. If the user is not available, state the assumption in the report.

### Step 3 — Cloud and service choice (L0)
- Explicit `--cloud`: use it; report anything it cannot support.
- `auto` or `--compare-clouds`: score AWS, GCP, Azure 1-5 on compatibility, operations effort, security fit, region/residency fit, migration effort, cost. Show weights. Recommend one, and state what would change the recommendation.
- Load only the matching `references/<cloud>.md`. Prefer managed containers or serverless. Kubernetes or managed AI services only with a written justification from Step 2 evidence.
- **Compute.** An explicit `--compute` is honoured if it belongs to the chosen cloud; a mismatch (for example `--cloud gcp --compute lambda`) stops with a question. With `auto`, start from the cloud default and move away only on evidence from Step 2: GPU → `ecs-ec2` (AWS) / `cloud-run` with GPU (GCP) / `container-apps` with GPU or `aks` (Azure); short event-driven work → `lambda`; an existing Kubernetes platform → `eks`/`gke-autopilot`/`aks`. Check the choice against current platform limits in official docs (request timeout, memory, payload size, GPU regions) and record the reasons. The choice goes into `ARCHITECTURE.md`, the Terraform `compute` default, and the report.
- **Architecture.** Use `--arch`, default `amd64`. Before choosing `arm64`, check that the base image and every native dependency publish arm64 builds.
- **Cost.** Use `infracost breakdown --path infra/terraform/envs/<env>` if installed. Otherwise, fetch official pricing pages if a web tool is available. Every cost line carries a source URL and retrieval date. Without a source, give a range labelled `UNVERIFIED ESTIMATE` and the usage assumptions behind it. Never state point prices from memory.

### Step 4 — Generate container and Terraform (L1)
Follow `references/terraform.md` and the cloud reference. Non-negotiables:
- Dockerfile: multi-stage, base image pinned by digest, non-root user, no secrets in `ARG`/`ENV`, health check where the platform uses it. For `lambda`, an AWS Lambda base image or the runtime interface client.
- `.dockerignore` (or a `.proposed` change to it) excludes at least `.git`, `.env*`, `*.pem`, `*.key`, `*.tfstate*`, `.terraform`, `*.tfvars`. devsecops-deploy refuses to build without these.
- `<env>.example.tfvars`: every non-secret variable with a placeholder (`region`, `app`, `owner`, budget amount, alert email). No secret variables at all; secrets live in the secret manager.
- Terraform: `required_version` and provider versions pinned; one state per environment; remote backend with encryption, versioning and locking; secrets come from the cloud secret manager or provider-managed credentials, never from variables with defaults; outputs that carry secrets marked `sensitive`.
- Least-privilege IAM per workload; no `*` action on `*` resource. Private networking for data stores. Ingress only via the load balancer or platform endpoint on 443.
- Every resource tagged/labelled `app`, `env`, `owner`, `managed-by=terraform`.
- Observability per env: log retention set, alarms for 5xx rate, latency and health, and a **budget alert** per environment.
- **Deploy interface.** Every `envs/<env>` root module implements the interface in `references/terraform.md` ("Deploy interface"): variables `image` (digest-pinned or empty), `compute`, `cpu_architecture`, the `count` gate on app resources, and the outputs `registry_url`, `compute`, `cpu_architecture`, `current_image`, `service_name`, `health_url`. The registry is created by Terraform with immutable tags and scan-on-push where the platform supports it.
- Rollback: images are referenced only by digest; the runbook explains how to redeploy the previous digest (`terraform output current_image` before a deploy). Database changes must be backward compatible for one release.
- Deploy targets are user-level, not per project: in the runbook, tell the user to create `~/.ai-engineering-skills/targets.json` from `$SKILL_DIR/assets/targets.example.json` once, listing their dev/sandbox account, project or subscription IDs. `devsecops-deploy` refuses any target not listed there as `dev`/`sandbox`. Do not write account IDs into the project.

### Step 5 — Generate CI/CD (L1)
Follow `references/github-actions.md`. Non-negotiables:
- `ci.yml`: on `pull_request` and `push` to `dev`. Lint, tests, build, secret scan, dependency scan, IaC scan, container scan. Top-level `permissions: contents: read`.
- Every third-party action pinned to a full commit SHA, with the version in a comment. Get the SHA from the action's official repository. If you cannot reach it, leave the job out and list it under `next_steps`. Never invent a SHA.
- Deploy workflows authenticate with OIDC. The trust policy pins the subject to `repo:<owner>/<repo>:environment:<env>`. `id-token: write` only on the deploy job.
- `deploy-dev.yml`: `workflow_dispatch` only by default, `environment: dev`.
- `deploy-stage.yml`/`deploy-prod.yml` (only if requested): `workflow_dispatch` only, protected `environment`, and the job runs only when the repository variable `<ENV>_DEPLOY_ENABLED` is `'true'`. The runbook explains how a human enables them.
- Evaluation gate: only if `evaluation/regression/` exists (the publishable subset from evaluate-app). Never reference `evaluation/runs/` or private datasets. Read `data_classification` from `evaluation/config.yaml`: for `confidential`, the gate runs deterministic metrics only (no LLM judge from a GitHub runner); otherwise a judge API key comes from a GitHub environment secret and the job is skipped on forks.
- Deploy workflows read backend settings from GitHub environment variables (`terraform init -backend-config=...` with values from `vars.*`), never from a committed `backend.<env>.hcl`.

### Step 6 — Validate (L2 in sandbox unless trusted)
Run what is installed; record version and exit code for each. Missing tool → `skipped`.

| Check | Command |
|---|---|
| Terraform format | `terraform fmt -check -recursive infra/terraform` |
| Terraform validate | per env, with `TF_DATA_DIR` from setup step 5: `terraform -chdir=infra/terraform/envs/<env> init -backend=false -input=false` then `terraform -chdir=... validate`; same for `bootstrap` |
| Terraform lint | `tflint --recursive` |
| IaC security | `trivy config .` → `checkov -d infra/terraform` |
| Dockerfile | `hadolint Dockerfile` |
| Workflows | `actionlint`; `zizmor .github/workflows` |
| Image build | `docker build` (trusted only; untrusted → `skipped`, because `RUN` executes project code) |

`terraform init -backend=false` still downloads providers. In untrusted mode, run it only if every provider source is in the registry allowlist in `references/terraform.md`; otherwise mark `skipped`.

### Step 7 — Report (L1)
`report.json` with `skill_specific`: `{requirements[], required_secrets[], migrations{tool, command}, cloud_decision{choice, scores, assumptions}, compute, cpu_architecture, compute_reasons[], costs[{item, monthly_range, source, retrieved}], files_written[], files_proposed[], infra_hash}`. Compute `infra_hash` with `$PY "$SKILL_DIR/scripts/hash_tree.py" infra/terraform Dockerfile .dockerignore --base "<project>"` (values files are excluded automatically) and store the whole JSON output: `devsecops-deploy` uses it to prove it deploys exactly what was validated. Also `report.md`, `docs/deploy/ARCHITECTURE.md` and `docs/deploy/RUNBOOK.md` (deploy dev, verify, roll back, tear down dev, enable stage/prod).

Verdict per safety contract section 8. Never call anything "production-ready". Say which checks passed.

Next steps always include, in this order: create `~/.ai-engineering-skills/targets.json`; create `infra/terraform/envs/dev/dev.tfvars` from the example; run `devsecops-deploy --env dev --target <id> --bootstrap` once, then `devsecops-deploy --env dev --target <id>`; set the listed secret values when the deploy asks; to publish, run `github-ready`.

## Audit modes (`--audit`, `--cost-optimize`)
Do Steps 1, 2 and 6 against existing files only. Findings get a severity, `path:line` and a concrete fix. Write only the report.

## Never
- Run `terraform apply`, `destroy`, `import` or `state` commands, or any cloud CLI command that changes resources.
- Run `terraform init` with the real backend.
- Push, create repositories, or change repository settings.
- Read cloud credential files.
- Generate deploy jobs that run on `pull_request_target`, or on `push` to stage/prod.
