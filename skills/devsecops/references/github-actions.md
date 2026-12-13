# GitHub Actions rules for devsecops

## Hard rules (every generated workflow)
1. Top-level `permissions: contents: read`. Grant more only on the job that needs it (`id-token: write` for OIDC deploy, `security-events: write` for SARIF upload).
2. Every `uses:` that is not a local path is pinned to a 40-character commit SHA, with the release in a comment: `uses: owner/action@<sha> # vX.Y.Z`. Resolve the SHA from the action's official repository (`git ls-remote https://github.com/<owner>/<action> refs/tags/<tag>`, and dereference annotated tags with `^{}`). If you cannot resolve it, do not emit the step; list it under next steps. Never write a made-up SHA.
3. Never use `pull_request_target` or `workflow_run` with a checkout of PR code.
4. Never put `${{ github.event.* }}`, `${{ github.head_ref }}` or any user-controlled value directly inside `run:`. Pass it through `env:` and quote it: `run: echo "$TITLE"`.
5. `actions/checkout` with `persist-credentials: false` unless a later step must push.
6. `concurrency:` on deploy workflows (`group: deploy-<env>`, `cancel-in-progress: false`).
7. `timeout-minutes:` on every job.
8. Artifacts: `retention-days` set (7 for CI); never upload `.env`, state, `evaluation/runs/` or agent run logs.
9. Secrets are never available to workflows triggered by forks; do not design around that.

## OIDC trust, per cloud (subject pinned to one repo and one environment)
| Cloud | Official action | Trust condition |
|---|---|---|
| AWS | `aws-actions/configure-aws-credentials` | IAM OIDC provider `token.actions.githubusercontent.com`; role trust: `aud` = `sts.amazonaws.com` and `StringEquals` `token.actions.githubusercontent.com:sub` = `repo:<owner>/<repo>:environment:<env>` |
| GCP | `google-github-actions/auth` | Workload Identity Pool provider with issuer `https://token.actions.githubusercontent.com`, attribute mapping `google.subject=assertion.sub`, `attribute.repository=assertion.repository`, and `attribute_condition` restricting `assertion.repository == '<owner>/<repo>'`; grant `roles/iam.workloadIdentityUser` to `principal://.../subject/repo:<owner>/<repo>:environment:<env>` only |
| Azure | `azure/login` | Federated identity credential on a user-assigned managed identity (or app registration): issuer `https://token.actions.githubusercontent.com`, subject `repo:<owner>/<repo>:environment:<env>`, audience `api://AzureADTokenExchange` |

No wildcards in subjects. One role/identity per environment, scoped to that environment's resources.

## ci.yml shape
```yaml
name: ci
on:
  pull_request:
  push:
    branches: [dev]
permissions:
  contents: read
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true
jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - uses: actions/checkout@<sha> # vX.Y.Z
        with: { persist-credentials: false }
      # language setup pinned by SHA
      # lint, unit tests, build
  security:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@<sha> # vX.Y.Z
        with: { persist-credentials: false, fetch-depth: 0 }
      # gitleaks (history), dependency scan, trivy config, container scan, actionlint
```

## deploy-<env>.yml shape
```yaml
name: deploy-dev
on:
  workflow_dispatch:
permissions:
  contents: read
concurrency:
  group: deploy-dev
  cancel-in-progress: false
jobs:
  deploy:
    if: ${{ vars.DEV_DEPLOY_ENABLED == 'true' }}   # stage/prod use STAGE_/PROD_ and stay 'false' until a human enables them
    runs-on: ubuntu-latest
    timeout-minutes: 30
    environment: dev                                  # stage/prod: protected, required reviewers
    permissions:
      contents: read
      id-token: write
    steps:
      - uses: actions/checkout@<sha> # vX.Y.Z
        with: { persist-credentials: false }
      # cloud auth via OIDC (official action, pinned)
      # registry login (OIDC credentials), docker build --platform linux/<cpu_architecture>, tag ${{ github.sha }}, push
      # read the digest from the registry, IMAGE=<registry_url>@sha256:...
      # terraform init -backend-config from vars.TF_BACKEND_* (environment variables, not a committed file)
      # non-secret values as TF_VAR_* from environment variables (no tfvars file in CI); secrets stay in the secret manager
      # plan -var "image=$IMAGE" -out=tfplan; never run `terraform show -json` or `output -json` in logs; apply tfplan
      # migrations (if any): update the job with migration_image, run it, then switch the app
      # wait for the platform rollout, smoke test health_url; on failure re-apply with the previous current_image
```
For dev the `if:` gate may be removed once the user has verified the first manual deploy; record that in the runbook.

## Evaluation gate (optional)
Only when `evaluation/regression/` exists. Run the project's regression command on that publishable subset. Judge API keys, if needed, come from an environment secret, and the job is skipped on forks.
