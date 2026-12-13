---
name: devsecops-deploy
description: Deploy the infrastructure and app that devsecops generated and validated - on the compute devsecops chose (for example ECS Fargate, Lambda, Cloud Run, Container Apps) - to a registered dev or sandbox target only. Bootstraps remote state, checks app secrets are set, builds and scans the container image for the right CPU architecture, pushes it, runs database migrations, and deploys by digest from a saved Terraform plan the user confirms. User-invoked only. Not for generating infrastructure (devsecops), publishing code (github-ready), or stage/prod.
disable-model-invocation: true
metadata:
  version: "1.3.0"
  max-authority: "L3, dev/sandbox only, explicit invocation only"
---

# devsecops-deploy

Apply exactly what was validated, to exactly the dev target the user confirmed, and nothing else.

## Invocation guard
This skill runs only when the user explicitly invoked it in their own message (`/devsecops-deploy` or `$devsecops-deploy`). If you are reading this because you decided on your own that a deploy would help, stop now and tell the user the command to run instead.

## Before anything else
These skills are installed once for the user and called from any repository. Do this setup every run:
1. Read `references/safety-contract.md` in this skill's folder, including section 11 (global use). Every action here is L3.
2. Resolve `SKILL_DIR` as an absolute path: `${CLAUDE_SKILL_DIR}` if it was replaced with a real path, otherwise the directory containing this SKILL.md. It must be under the user's home skills folder, not inside the project (section 11). Never run a script by a relative path. Pick `PY`: `python3`, else `python`, else `py -3` on Windows.
3. Preflight: `$PY "$SKILL_DIR/scripts/preflight.py" "<project>" --skill devsecops-deploy`. Apply section 11 to its `scope` output before going further.
4. Run folder: `$PY "$SKILL_DIR/scripts/run_dir.py" new --skill devsecops-deploy --project "<project>"` → `RUN`. Save preflight output as `RUN/preflight.json`; start `RUN/run-log.jsonl`.
5. Terraform working data outside the project: `$PY "$SKILL_DIR/scripts/run_dir.py" state --project "<project>" --name tfdata-<env>` → set `TF_DATA_DIR` to the printed `state_dir` for every `terraform` command in this run (same value for init, plan and apply).

## Secrets never touch disk or the conversation
- Read Terraform outputs only with `$PY "$SKILL_DIR/scripts/tf_outputs.py" --chdir <env dir>`. Never run `terraform output -json`, `-raw`, or `terraform output <name>` yourself: they print sensitive values in plain text.
- Inspect plans only with `$PY "$SKILL_DIR/scripts/plan_guard.py" --plan-file ... --chdir <env dir>`. Never run `terraform show -json` yourself or save its output: plan JSON can contain sensitive values in plain text.
- Plan files (`tfplan*`) also contain values. They live only in `RUN` and are removed at the end of every run, success or not: `$PY "$SKILL_DIR/scripts/run_dir.py" scrub --run "$RUN"`.
- Application secret **values** are set by the user, in their own terminal, never typed into this conversation. This skill only checks that a value exists.

## Inputs
| Input | Default | Meaning |
|---|---|---|
| `--env dev\|sandbox` | required | Any other value is refused, with no exceptions |
| `--target ID` | required | AWS account ID, GCP project ID, or Azure subscription ID |
| `--bootstrap` | off | One-time setup of the remote state backend for this target (step 2) |
| `--dry-run` | off | Read-only checks and plan summaries where possible. Builds nothing, pushes nothing, applies nothing |
| `--allow-dirty` | off | Allow building from uncommitted changes. The tag becomes `<sha>-dirty-<UTC time>` |
| `--allow-replace ADDR` | none | Repeatable. Approves delete/replace of one named resource address |
| `--skip-migrations` | off | Deploy without running migrations (only if the user states the schema is unchanged) |
| `--rollback` | off | Redeploy the image that was running before the last deploy. No build, no push, no migrations |
| `--destroy-dev` | off | Tear down the dev environment (separate confirmation, dev only) |

## Preconditions (stop with the reason if any fails)
1. **Targets.** `~/.ai-engineering-skills/targets.json` (or `$AI_ENGINEERING_SKILLS_HOME/targets.json`) exists. If missing, show `$SKILL_DIR/assets/targets.example.json` and stop. A project `.devsecops/targets.json` may only narrow it: when present, the target must pass both.
2. **Validated infrastructure.** `$PY "$SKILL_DIR/scripts/run_dir.py" latest --skill devsecops --project "<project>"` finds a report with verdict `PASS`, or `INCOMPLETE` with the user acknowledging each skipped check by name in this conversation. Then `$PY "$SKILL_DIR/scripts/hash_tree.py" infra/terraform Dockerfile .dockerignore --base "<project>"` must equal `skill_specific.infra_hash.tree_sha256`. Values files (`*.tfvars`, `backend.*.hcl`) are excluded from this hash; the plan covers them.
3. **Values file.** `infra/terraform/envs/<env>/<env>.tfvars` exists and is git-ignored (`git check-ignore`). If missing, show `<env>.example.tfvars` and ask the user to create it. It must contain no secret values: if a variable named like `*password*`, `*secret*`, `*token*` or `*key*` has a value in it, stop.
4. **Compute decision.** The report's `skill_specific.compute` and `cpu_architecture` are set. This skill never changes them.
5. **Reviewed code.** Trust mode is `own`, or the user confirms in this conversation that they reviewed `infra/terraform` and the `Dockerfile` (Terraform providers and every `RUN` line of the Dockerfile execute on this machine).
6. **Tools.** `terraform`, the cloud CLI, and `docker` or `podman` (not needed for `--rollback` or `--destroy-dev`).

## Where it deploys
Exactly where the devsecops report says: `skill_specific.compute` (for example `ecs-fargate` = ECS tasks on Fargate behind a load balancer), in the account/project/subscription `--target`, in the region from the targets file. Say it at the start: *"Deploying <app> as <compute> to <cloud> <target> in <region>."*

## Procedure

### 1. Identity and target
- AWS: `aws sts get-caller-identity` → `Account`, `Arn`. Refuse if the ARN ends in `:root`.
- GCP: `gcloud config get-value project` and `gcloud config get-value account`.
- Azure: `az account show --query "{id:id,user:user.name}"`.

The real ID must equal `--target`. Then `$PY "$SKILL_DIR/scripts/check_target.py" --targets ~/.ai-engineering-skills/targets.json --cloud <cloud> --id <real ID> --region <region>` (and against `.devsecops/targets.json` if it exists). Any non-zero exit: stop.

### 2. Remote state backend
`infra/terraform/envs/<env>` uses a partial backend configuration from `backend.<env>.hcl` (git-ignored).
- **File exists:** go to step 3.
- **File missing, no `--bootstrap`:** stop and explain that this target needs a one-time `--bootstrap`.
- **`--bootstrap`:** `infra/terraform/bootstrap` keeps its local state outside the project, in `state_dir` from `run_dir.py state --project "<project>" --name bootstrap-<cloud>-<target>`:
  ```
  terraform -chdir=infra/terraform/bootstrap init -input=false -backend-config="path=<state_dir>/terraform.tfstate"
  terraform -chdir=infra/terraform/bootstrap plan -input=false -var-file=../envs/<env>/<env>.tfvars -out="$RUN/tfplan-bootstrap"
  $PY "$SKILL_DIR/scripts/plan_guard.py" --plan-file "$RUN/tfplan-bootstrap" --chdir infra/terraform/bootstrap --expect-var region=<region>
  ```
  Confirm (ACTION: create the state storage for <env>), re-check the plan hash, apply `"$RUN/tfplan-bootstrap"`. Read `state_backend` with `tf_outputs.py --chdir infra/terraform/bootstrap` and write `backend.<env>.hcl` from it (L1, git-ignored). Tell the user where the bootstrap state is kept and that it must not be deleted.

### 3. Initialise and read current state
```
terraform -chdir=<env dir> init -input=false -backend-config=backend.<env>.hcl
$PY "$SKILL_DIR/scripts/tf_outputs.py" --chdir <env dir>
```
- `previous_image` = `outputs.current_image` (empty before the first app deploy).
- `outputs.compute` present and different from the report's `compute`: stop (a redesign, not a deploy).
- Exit code 3 (an interface output is marked sensitive): stop; that is a devsecops defect.
- `first_deploy: true` → step 4. Otherwise → step 5.

### 4. Foundation (first deploy only)
```
terraform -chdir=<env dir> plan -input=false -var-file=<env>.tfvars -var "image=" -var "migration_image=" -out="$RUN/tfplan-foundation"
$PY "$SKILL_DIR/scripts/plan_guard.py" --plan-file "$RUN/tfplan-foundation" --chdir <env dir> --expect-var image= --expect-var compute=<compute> --expect-var region=<region>
```
Confirm (ACTION: create the dev foundation: network, registry, data stores, secret containers, IAM, logs, alarms, budget; no app yet). Re-check the plan hash, apply, re-read outputs (step 3).

### 5. App secrets have values
For every ID in `outputs.secret_ids`, check that a current value exists, with the metadata-only commands in `references/registry.md` ("Secrets"). Never read a value. If any is missing: stop, list the missing names, and show the user the command to set each one **in their own terminal** (from a file or a prompt, never as a command-line argument). Continue only when all exist.

### 6. Image (skipped for `--rollback` and `--dry-run`)
1. **Tag.** `git rev-parse --short=12 HEAD`. Uncommitted changes without `--allow-dirty`: stop. With it: `<sha>-dirty-<UTC yyyymmddThhmmssZ>`. No git: stop.
2. **Already pushed?** Look up `<registry_url>:<tag>` (`references/registry.md`). If it exists, reuse its digest and go to step 7. A pushed tag is never rebuilt or overwritten.
3. **Build context check.** `RUN/preflight.json` → `security.dockerignore`: if `.dockerignore` is missing or its `missing` list is not empty, stop and tell the user which entries to add (this is how `.env` files and keys end up inside images).
4. **Build locally:** `docker build --pull --platform linux/<cpu_architecture> -t <registry_url>:<tag> -f Dockerfile .` No `--build-arg` carrying secrets. For `compute: lambda`, the Dockerfile uses an AWS Lambda base image or includes the Lambda runtime interface client (devsecops generates it that way).
5. **Scan:** `trivy image --scanners vuln,secret --severity HIGH,CRITICAL --format json -o "$RUN/image-scan.json" <registry_url>:<tag>`. **Any secret finding: stop, do not push.** Vulnerability counts go into the confirmation. Trivy missing: record `skipped` and say so in the confirmation.
6. **Confirm the push** (ACTION: push image `<registry_url>:<tag>`; no running service changes; SCOPE: tag, git SHA, architecture, scan counts; REVERSIBLE: yes, delete the image). Wait for the exact ID.
7. **Log in, push, log out** (`references/registry.md`), credentials through stdin only.
8. **Digest from the registry**, not the local build: `IMAGE=<registry_url>@sha256:<64 hex>`. Anything else: stop.

**`--rollback`:** take `previous_image` and `image` from the last successful devsecops-deploy report for this project (`run_dir.py latest --skill devsecops-deploy`). Proceed only if `outputs.current_image` still equals that report's `image` (nothing was deployed since, for example by the CI workflow). If not, show both images and ask which to deploy. `IMAGE` must be non-empty and digest-pinned. Skip step 7.

### 7. Database migrations (only if the devsecops report lists a migration tool; not with `--skip-migrations` or `--rollback`)
Migrations must be backward compatible with the running version (devsecops rule), so they run **before** the app switches:
1. `terraform -chdir=<env dir> plan -input=false -var-file=<env>.tfvars -var "image=<previous_image>" -var "migration_image=$IMAGE" -out="$RUN/tfplan-migrate"` (only the migration job changes; on a first deploy `previous_image` is empty), then `plan_guard.py --plan-file "$RUN/tfplan-migrate" --chdir <env dir> --expect-var migration_image=$IMAGE --expect-var "image=<previous_image>" --expect-var compute=<compute>`.
2. Confirm (ACTION: update the migration job to the new image and run it once), re-check the hash, apply, then run the job with the command for this compute in `references/registry.md` ("Migrations") and wait for it to finish. Record its exit status. Show only the last 50 log lines.
3. Job failed: stop. The running app is untouched. Never run down-migrations automatically.

### 8. Plan the app deploy
```
terraform -chdir=<env dir> plan -input=false -var-file=<env>.tfvars -var "image=$IMAGE" -var "migration_image=$IMAGE" -out="$RUN/tfplan"
$PY "$SKILL_DIR/scripts/plan_guard.py" --plan-file "$RUN/tfplan" --chdir <env dir> --expect-var "image=$IMAGE" --expect-var compute=<compute> --expect-var cpu_architecture=<arch> --expect-var region=<region> [--allow-replace ADDR ...]
```
Exit code 3: show `unapproved_destructive`, `var_mismatches`, `unknown_actions` and stop. Show `privilege_changes` prominently even when not blocking.

### 9. Cost
`infracost breakdown --path <env dir>` if installed; otherwise "cost not estimated" plus the sourced ranges from the devsecops report. Never invent a figure.

### 10. Confirm the deploy
Confirmation block with these extra lines:
```
COMPUTE:     <compute> (<cpu_architecture>)
IMAGE:       <IMAGE>
PREVIOUS:    <previous_image or "none (first deploy)">
MIGRATIONS:  <ran: ok | skipped (reason) | none>
```
SCOPE = plan_guard counts plus `plan_sha256`. REVERSIBLE = "yes: --rollback redeploys PREVIOUS" (first deploy: "destroy dev"). Wait for the exact ID.

### 11. Apply and verify
1. Recompute the SHA-256 of `RUN/tfplan`; it must equal the confirmed `plan_sha256`. Then `terraform -chdir=<env dir> apply -input=false "$RUN/tfplan"`.
2. `tf_outputs.py` again: `current_image` must equal `IMAGE`.
3. Wait for the platform rollout (`references/registry.md`, "Rollout", 10-minute limit).
4. Smoke-test `health_url`: up to 5 attempts, 10 s apart, 5 s timeout each.

### 12. On failure
- Apply failed part-way: report what changed (plan_guard on a fresh plan, never raw plan JSON); do not re-apply automatically.
- Rollout or smoke test failed: offer `--rollback`. First deploy: offer `--destroy-dev` or fix-and-redeploy.
- Never destroy to recover.

### 13. Finish (always, including after a stop or failure)
- `RUN/report.json` with `skill_specific`: `{cloud, target_id, region, env, compute, cpu_architecture, bootstrap, git_sha, image_tag, image, image_scan, previous_image, migrations, first_deploy, plan_sha256, counts, privilege_changes, applied, service_name, endpoints[], rollout, smoke_results[]}` and `report.md`.
- `$PY "$SKILL_DIR/scripts/run_dir.py" scrub --run "$RUN"` and `docker logout <registry host>`.
- Tell the user where `RUN` is.

## `--dry-run`
Steps 1-3 always. Then, with no side effects: if `first_deploy`, the foundation plan summary (step 4) and stop; otherwise the secrets check (step 5) and, only if the image for the current commit is already in the registry, the app plan summary (step 8). Never builds, pushes, applies or runs migrations. Scrub at the end.

## `--destroy-dev`
Only for `dev`/`sandbox`, after the preconditions and steps 1-3. `terraform -chdir=<env dir> plan -destroy -input=false -var-file=<env>.tfvars -out="$RUN/tfdestroy"`, summarise with plan_guard (it exits 3 because everything is a delete; expected here, so show the full list), confirmation with `REVERSIBLE: no` and data-loss warnings for every database, bucket and secret. Apply `RUN/tfdestroy` only after the exact ID is typed back. Then scrub. The bootstrap state storage is not destroyed; explain how to remove it manually if wanted.

## Never
- Deploy to stage or prod, or to any ID not registered as dev/sandbox.
- Use credentials other than those the CLI already has; read credential files; accept secret values in the conversation.
- Run `terraform output -json/-raw`, `terraform show -json`, or save plan JSON.
- Run `terraform state rm/mv/import`, `taint`, `force-unlock`, or `apply -replace` outside an approved plan.
- Deploy by tag, rebuild or overwrite a pushed tag, push an image with a secret finding, or pass registry credentials on the command line.
- Change `compute`, `cpu_architecture`, IAM for the deploy identity, logging, alarms, encryption or budgets.
