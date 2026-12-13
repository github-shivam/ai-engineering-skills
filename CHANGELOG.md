# Changelog

All skills share a version line. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [SemVer](https://semver.org/).

## [1.3.0] — 2026-12-12

Gap review fixes: secrets handling, a first deploy that works end to end, and runnable evaluations.

### Security
- Terraform's raw outputs and plan JSON contain sensitive values in plain text. New `tf_outputs.py` and in-memory `plan_guard.py` read them without writing to disk and return only interface fields; `--expect-var` is limited to deploy-interface variables. Plan files are scrubbed from the run folder after every deploy (`run_dir.py scrub`).
- Images: `.dockerignore` must exclude `.env*`, keys, state and tfvars (checked by preflight); Trivy scans for secrets as well as vulnerabilities, and any secret blocks the push.
- App secret values are never read or typed in chat; deploys check that each has a value from metadata only and tell the user how to set it in their own terminal.
- evaluate-app: the agent asks for approval before reading confidential documents (the agent's own provider sees them); the judge script enforces local/private endpoints for confidential data and refuses same-family judges.
- `--dry-run` redefined in the contract: never L3, never writes in the project, L2 only where a skill says so.

### Added
- devsecops-deploy: `--bootstrap` (state storage with local state kept in the user's state folder, writes git-ignored `backend.<env>.hcl`), `<env>.tfvars` handling, region check against the target, secrets check, database migrations before the app switch (`migration_image`), `--skip-migrations`, safe rollback (refuses if something else deployed since), per-cloud secret and migration commands.
- Terraform deploy interface: `region`, `migration_image`, outputs `secret_ids`, `migration_job`, `cluster_name`, `resource_group`, `k8s_namespace`; bootstrap module spec; partial backend config; dev-only registry force delete; Lambda base-image rule.
- evaluate-app: `runner.py` (CLI/HTTP, attempts, timeouts, concurrency, resume, never prints questions) and `judge.py` (OpenAI-compatible, untrusted-data wrapping, JSON validation) copied into the project; `apply_grades.py`; agreement keys by attempt.
- github-ready: publish on `INCOMPLETE` with per-check acknowledgement; secret scans, licence and file size can never be skipped. Remote branch check without fetching.
- `run_dir.py state`, `scrub`, `prune`; Terraform working data (`TF_DATA_DIR`) kept outside the project.
- 15 new tests (51 total), including a fake local model server for the judge.

### Fixed
- evaluate-app read results from the wrong path in scoring and summary steps.
- Filling in `dev.tfvars` no longer invalidates devsecops' validation hash (values files are excluded; the plan covers them).

## [1.2.0] — 2026-12-12

### Added
- devsecops `--compute` (`ecs-fargate`, `lambda`, `ecs-ec2`, `eks`, `cloud-run`, `gke-autopilot`, `container-apps`, `app-service`, `aks`) and `--arch amd64|arm64`, recorded in the report, ARCHITECTURE.md and Terraform.
- Terraform deploy interface: digest-only `image` variable (empty = foundation only), `compute`, `cpu_architecture`, a `count` gate on app resources, and standard outputs (`registry_url`, `current_image`, `service_name`, `health_url`, ...).
- devsecops-deploy image pipeline: git-SHA tag, idempotent reuse of pushed tags, local build for the target architecture, Trivy scan, separate push confirmation, credentials via stdin only, digest read from the registry, deploy by digest; first-deploy foundation phase; platform rollout checks per compute; rollback by digest without rebuilding. Per-cloud commands in `references/registry.md`.
- `plan_guard.py --expect-var NAME=VALUE`: blocks a plan whose image, compute or architecture differs from what was confirmed.
- `--allow-dirty` for builds from uncommitted changes (tag marked `-dirty-`).

### Changed
- Confirmation blocks may carry extra lines (COMPUTE, IMAGE, PREVIOUS); none may be removed.

## [1.1.0] — 2026-12-12

Built for global installation: one install per user, used in any repository.

### Added
- `run_dir.py`: run logs and reports live in `~/.ai-engineering-skills/runs/<project>-<hash>/` (or `$AI_ENGINEERING_SKILLS_HOME`), never inside the project.
- Preflight `scope` section: refuses to crawl the home folder or a drive root, asks to confirm folders without project files, flags subfolders of larger repositories, and detects project-level skills or slash commands named like this suite (possible impersonation), including in parent folders up to the repository root.
- Safety contract section 11 (global use): skill-location check, write boundaries, user-level settings, Python launcher selection (`python3` / `python` / `py -3`).
- github-ready: project-level skills reported as findings; monorepo subfolders publish only with `--history fresh`, built in a separate clone or worktree.
- Tests for scope detection and run folders (33 total); a benign lookalike skill in the hostile fixture; cross-repository trigger prompts.

### Changed
- Deploy targets moved to the user-level `~/.ai-engineering-skills/targets.json`; a project's `.devsecops/targets.json` can only narrow it.
- devsecops-deploy keeps plan files in the run folder, not in the project.
- Project instruction files (`AGENTS.md`, `CLAUDE.md`) may make skills stricter, never looser.

### Removed
- Writing `.agent-reports/` into projects and editing their `.gitignore` for it.

## [1.0.0] — 2026-12-12

First public release. Rewrite of the private 0.x starter skills.

### Added
- Shared safety contract (authority levels L0-L3, untrusted-by-default mode with sandbox, prompt-injection rules, typed-back confirmations, secret handling, common verdicts, run logs) carried by every skill.
- `devsecops-deploy`: a separate, explicit-only deploy skill limited to registered dev/sandbox targets, with plan hashing, destructive-change blocking (`plan_guard.py`) and target allowlisting (`check_target.py`).
- `evaluate-app`: config gate (`evaluation/config.yaml`), human review checkpoint, held-out isolation, judge tiers (none / single / panel), calibration with Cohen's kappa, budget gate, private-data `.gitignore`, publishable `evaluation/regression/` subset.
- New helpers: `validate_dataset.py`, `retrieval_metrics.py`, `agreement.py`, `hash_tree.py`, `plan_guard.py`, `check_target.py`.
- `github-ready`: provenance and licence checks for downloaded code, `--history fresh`, owner type checks for users and organizations, staged-snapshot scanning, per-ecosystem checklist.
- `devsecops`: per-cloud references, Terraform and GitHub Actions rule sets, sourced cost estimates, stage/prod pipelines generated switched off.
- Unit tests (26), trigger prompts, hostile fixtures, CI without third-party actions (`tools/github-ci.yml`).
- Installer `--upgrade` (with backup), `--dry-run`, `--skills`.

### Changed
- `github-ready` is review-only by default; publishing requires `--publish --owner --name`.
- `devsecops` no longer deploys; `--deploy` moved to `devsecops-deploy`.
- `preflight.py` rewritten: glob-based detection, security signals (env files, large files, escaping symlinks, code that runs on install, risky `.git/config`), safe git invocation, credential redaction.
- `summarize.py` rewritten: schema validation with line numbers, attempt policies, bootstrap intervals, thresholds, baseline comparison.
- Scripts are always called by absolute skill path.

### Removed
- Deploying from `devsecops`. "Or equivalent" natural-language deploy triggers.
