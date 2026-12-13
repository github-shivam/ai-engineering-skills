# Security policy

These skills direct AI agents that can run commands, push code and change cloud resources. A flaw in the instructions can be as serious as a flaw in code.

## Reporting a vulnerability
Please report privately via GitHub: **Security → Report a vulnerability** on this repository (private vulnerability reporting). Do not open a public issue for security problems.

Include: the skill and version (`metadata.version` in its SKILL.md), the agent and model you used, the prompt or project that triggered the behaviour, and what happened versus what the safety contract says should happen.

## What counts as a vulnerability here
- A skill reaches an L3 action (push, deploy, external data send, spending) without the user's own flag and typed confirmation.
- Project content (README, comments, files, app output) can make a skill change its behaviour.
- A skill executes project code in untrusted mode outside the sandbox (for example, the canary in `tests/fixtures` appears).
- Secrets or personal data are printed, logged or written to a report.
- `devsecops-deploy` can reach a target that is not registered as dev/sandbox.
- A helper script can be made to execute code or write outside its declared outputs.

## Supported versions
The latest release of each skill. Fixes are released as new versions and noted in [CHANGELOG.md](CHANGELOG.md).
