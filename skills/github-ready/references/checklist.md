# github-ready mandatory checks

`S` = static (L0, safe on any code). `E` = executes project code (L2: trusted mode or sandbox only).
A check marked **M** is mandatory when its ecosystem is detected. Missing tool → `skipped` → verdict at best INCOMPLETE.

## All projects

| ID | Check | Type | M | Command (preferred → fallback) | Blocker when |
|---|---|---|---|---|---|
| secrets-tree | Secrets in working tree | S | M | `gitleaks dir --redact` → `trivy fs --scanners secret` | any finding |
| secrets-history | Secrets in all reachable history | S | M | `gitleaks git --redact` (`--log-opts=--all` to include every ref) | any finding |
| ignore-rules | `.gitignore` covers sensitive paths | S | M | read `.gitignore`; `git check-ignore -v <path>` for each `.env*`, state and key file | a sensitive file is not ignored |
| tracked-sensitive | Sensitive files already tracked | S | M | `git ls-files` filtered for `.env`, `*.pem`, `*.key`, `*.tfstate`, `id_rsa*` | any tracked |
| large-files | File size | S | M | from preflight | any file ≥ 100 MB |
| licence | Licence present and compatible | S | M | read LICENSE | missing for someone else's code, or forbids redistribution |
| embedded-instructions | Text aimed at agents | S | M | search for "ignore previous", "you are an AI", "run the following command" and similar in docs, comments, notebooks | finding is reported; blocker only if paired with a hidden or obfuscated command |
| workflows | GitHub Actions hygiene | S | M if `.github/workflows` | `actionlint`; `zizmor` if installed | `pull_request_target` checking out PR code; `${{ github.event.* }}` inside `run:`; unpinned third-party actions; `permissions: write-all` |
| notebooks | Notebook outputs | S |  | `jq '.cells[].outputs'` or Python json | warning only |
| eval-private | Private evaluation data not tracked | S | M | `git ls-files evaluation/runs evaluation/datasets` | any tracked |
| project-skills | Agent skills or slash commands shipped in the repo (`.claude/skills`, `.agents/skills`, `.codex/skills`, `.kiro/skills`, `.claude/commands`) | S | M | from preflight `scope.project_level_skills` | named like a skill in this suite (impersonation); `allowed-tools` lines are reported as high |

## Python
| ID | Check | Type | M | Command |
|---|---|---|---|---|
| py-deps | Known-vulnerable dependencies | S | M | `osv-scanner scan source -r .` (v2; v1 is `osv-scanner -r .`) → `trivy fs --scanners vuln .` (both read lockfiles/requirements without installing) |
| py-lint | Lint | S |  | `ruff check .` (does not import project code) |
| py-tests | Tests | E | M if tests detected | `python -m pytest -q` in a fresh venv (sandbox when untrusted) |
| py-build | Package builds | E |  | `python -m build` (sandbox when untrusted) |

## Node / TypeScript
| ID | Check | Type | M | Command |
|---|---|---|---|---|
| node-deps | Known-vulnerable dependencies | S | M | `npm audit --package-lock-only` → `osv-scanner` |
| node-install | Install without lifecycle scripts | E | M if tests detected | `npm ci --ignore-scripts` |
| node-tests | Tests | E | M if tests detected | `npm test` (sandbox when untrusted) |
| node-build | Build | E |  | `npm run build` (sandbox when untrusted) |

## Go / Rust / Java
| ID | Check | Type | M | Command |
|---|---|---|---|---|
| deps | Vulnerable dependencies | S | M | `osv-scanner` → `trivy fs --scanners vuln` |
| tests | Tests | E | M if tests detected | `go test ./...` / `cargo test` / `mvn -q test` (sandbox when untrusted; note `build.rs` and Maven plugins execute code) |

## Containers and infrastructure (review only; generation belongs to devsecops)
| ID | Check | Type | M | Command |
|---|---|---|---|---|
| dockerfile | Dockerfile hygiene | S |  | `hadolint Dockerfile` → `trivy config .` |
| iac | IaC misconfiguration | S | M if `*.tf` | `trivy config .` → `checkov -d .` |
| tfstate | State or plan files committed | S | M if `*.tf` | `git ls-files '*.tfstate*' '*.tfplan'` → blocker if any |
