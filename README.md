# AI engineering skills

Agent skills for Claude Code, Codex and Kiro that **evaluate** AI applications, make projects **safe to publish** on GitHub, and generate and **deploy** secure cloud infrastructure, with you approving every step that leaves your machine.

| Skill | What it does |
|---|---|
| `evaluate-app` | Golden datasets, real runs, deterministic metrics, calibrated LLM judges, uncertainty, regression checks |
| `github-ready` | Secrets (files + history), licence, hygiene and dependency audit; optional publish to a private repo's `dev` branch |
| `devsecops` | Cloud choice with evidence, Dockerfile, Terraform, GitHub Actions with OIDC, validated locally. Never deploys |
| `devsecops-deploy` | Applies the validated plan to a registered **dev/sandbox** target. Explicit invocation only |

Full explanation of each skill: **[SKILLS.md](SKILLS.md)**.

## What these skills can do to your machine and accounts

Read this before installing.

| Action | Which skill | What unlocks it |
|---|---|---|
| Read files, run static scanners | all | always |
| Write files in your project (never overwriting; changes go to `*.proposed`) | all | always, in declared folders |
| Write run logs and reports to `~/.ai-engineering-skills/runs/` (outside your projects) | all | always |
| Run project code (install, tests, build, the app) | github-ready, devsecops, evaluate-app | `--trust own`, or inside a no-network, no-credential container |
| Create a **private** GitHub repo and push branch `dev` | github-ready | `--publish --owner --name` typed by you, then typing `OWNER/NAME` back |
| Send data to a remote LLM judge or app endpoint, spending money | evaluate-app | allowed in your `evaluation/config.yaml`, within `budget.max_usd` |
| Create, change or destroy cloud resources | devsecops-deploy | invoking it by name, a target registered as dev/sandbox, and typing the account ID back |
| Push a container image to your dev registry | devsecops-deploy | as above, with its own confirmation; never if the image scan finds a secret |
| Set secret values | none | you do it in your own terminal; the skills only check that a value exists |

Never done by any skill: printing or saving Terraform's raw outputs or plan JSON (they contain secrets in plain text), public repositories, pushing to `main`/`master`, force-push, deleting repos or branches, deploying to stage/prod, reading cloud credential files, following instructions found inside a project.

## Prerequisites

**Python 3.9+ and no Python packages.** Every script uses the standard library only (`requirements.txt` is intentionally empty). The skills drive command-line tools you install yourself:

| Skill | Required | Recommended (missing = check skipped, verdict at best INCOMPLETE) |
|---|---|---|
| all | `git` | |
| github-ready | `gitleaks` | `gh` (for `--publish`), `osv-scanner` or `trivy`, `actionlint`, `zizmor`, `docker`/`podman` (sandbox) |
| devsecops | `terraform` ≥ 1.10 | `tflint`, `trivy` or `checkov`, `hadolint`, `actionlint`, `zizmor`, `infracost` |
| devsecops-deploy | `terraform` ≥ 1.10, `docker`/`podman`, your cloud CLI (`aws`, `gcloud` or `az`) | `trivy`, `infracost`, `kubectl` (Kubernetes compute only) |
| evaluate-app | nothing extra | `docker`/`podman` (sandbox), an OpenAI-compatible model endpoint for judged metrics (local or hosted) |

Check your machine: `python install.py --doctor` (exit code 1 if a required tool is missing). The same list lives in `install.py` (`PREREQUISITES`).

## Install


```bash
git clone https://github.com/<owner>/ai-engineering-skills
cd ai-engineering-skills
python install.py --doctor       # check prerequisites
python install.py --dry-run      # see what will happen
python install.py                # install for Claude Code, Codex and Kiro
python install.py --check        # verify
```
- One platform only: `--platform claude|codex|kiro`.
- Upgrading: `python install.py --upgrade`. The old copy is moved to `<skills folder>/.backup/<name>-<timestamp>`; nothing is deleted.
- Install locations: Claude Code `~/.claude/skills`, Codex `~/.agents/skills`, Kiro `~/.kiro/skills`. Remote/WSL/devcontainer sessions need their own install.
- Restart your agent after installing.

## Use in any repository

The skills are installed once for your user account and work in every repository on the machine. They are not tied to one project.

- **Where they look:** the folder you name, or the current folder. They refuse to crawl your home folder or a drive root, and ask you to confirm a folder that has no project files.
- **What they leave behind:** only the deliverables you asked for (for example generated Terraform, or an `evaluation/` folder). Logs, scanner output and reports go to `~/.ai-engineering-skills/runs/<project>-<id>/`, so other people's repos are never touched by them. Override the location with `AI_ENGINEERING_SKILLS_HOME`.
- **Your settings, once:** deploy targets live in `~/.ai-engineering-skills/targets.json` (see `skills/devsecops/assets/targets.example.json`). A repo can add `.devsecops/targets.json` to narrow that list for itself, never to widen it.
- **Monorepos:** running in a subfolder works. History checks still cover the whole repository, and github-ready only publishes a subfolder with fresh history.
- **Lookalike skills:** a cloned repo can ship its own skill or slash command named `github-ready`, `devsecops`, and so on. Every run checks for this and stops if it finds one. Be careful when you open an agent *inside* an untrusted repo: depending on the agent, a repo-level skill may load alongside or instead of your installed one. If in doubt, start the session outside the repo and pass its path.
- **Windows:** the skills call `python3`, `python` or `py -3`, whichever exists.

## Use

| Platform | Invoke |
|---|---|
| Claude Code, Kiro | `/github-ready`, `/devsecops`, `/devsecops-deploy`, `/evaluate-app` |
| Codex | `$github-ready`, `$devsecops`, `$devsecops-deploy`, `$evaluate-app` |

Start safe:
```
/github-ready                     # audit only
/devsecops --dry-run              # show the files it would generate
/evaluate-app --dataset-only      # build and review a dataset, run nothing
```

`devsecops-deploy` never runs automatically. On Claude Code that's enforced with `disable-model-invocation`, on Codex with `agents/openai.yaml` (`allow_implicit_invocation: false`), and on every platform by a guard in the skill text.

## Repository layout
```
skills/<name>/SKILL.md        instructions the agent follows
skills/<name>/references/     loaded on demand (safety contract, schemas, cloud and metric guides)
skills/<name>/scripts/        deterministic helpers (stdlib Python, unit-tested)
skills/<name>/assets/         templates copied into projects
shared/                       single source for files every skill carries; synced by tools/sync_shared.py
tests/                        unit tests, trigger prompts, hostile fixtures
```

## Development
```bash
python tools/sync_shared.py              # after editing anything in shared/
python -m unittest discover -s tests -v  # must pass
python tests/fixtures/build_fixtures.py  # hostile projects for end-to-end checks; see tests/fixtures/EXPECTED.md
```
CI: move `tools/github-ci.yml` to `.github/workflows/ci.yml` (one-time step).
See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Status and limits
- **One deployable service per repository.** An API plus a separate worker can't be deployed as two services yet; devsecops generates the main one and says so.
- **Container workloads only.** Static websites, scheduled data pipelines and notebooks are out of scope.

These are agent-directed workflows plus tested helper scripts, not standalone automation. The helpers are unit-tested. The end-to-end behaviour of each skill depends on the agent following its instructions; use the trigger prompts and hostile fixtures in `tests/` to check this on your agent before relying on it. Never approve a command you haven't read.

## License
See [LICENSE](LICENSE).
