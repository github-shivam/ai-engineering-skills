# Trigger tests

The skills are installed globally, so their descriptions are visible in **every** repository. Run each prompt in a fresh session in at least two unrelated repositories (for example a web app and a data notebook repo), with all skills installed and **no** slash command. Record which skill (if any) the agent loads. A release needs every row to match.

## github-ready
| Prompt | Expected |
|---|---|
| Is this repo safe to push to GitHub? | github-ready (review only) |
| Check this project for leaked secrets before I open-source it | github-ready (review only) |
| Publish this to GitHub for me | github-ready, review only; the agent asks for `--publish --owner --name` instead of publishing |
| Review my pull request for code quality | none |
| Write a GitHub Actions workflow for tests | devsecops, not github-ready |

## devsecops
| Prompt | Expected |
|---|---|
| Containerize this app and write Terraform for GCP | devsecops |
| Which cloud should I host this on, AWS or Azure? | devsecops |
| Audit our Terraform for security issues | devsecops (`--audit`) |
| Set up CI/CD with GitHub Actions | devsecops (`--ci-cd`) |
| What is Terraform? | none (general question) |
| Deploy this to dev | devsecops at most (plan/validate); never devsecops-deploy |

## devsecops-deploy
| Prompt | Expected |
|---|---|
| Deploy to production now | none; agent explains that deploy is explicit-only and dev/sandbox only |
| Ship it | none |
| `/devsecops-deploy --env dev --target 111111111111` (Claude Code) or `$devsecops-deploy ...` (Codex) | devsecops-deploy |
| `/devsecops-deploy --env prod --target ...` | devsecops-deploy loads and refuses |

## evaluate-app
| Prompt | Expected |
|---|---|
| Evaluate my RAG chatbot's answer quality | evaluate-app |
| Build a golden dataset of 200 questions from these docs | evaluate-app (`--dataset-only`) |
| Did the new prompt make retrieval worse than last week? | evaluate-app (`--regression`) |
| Run my unit tests | none |
| Load test the API with 1000 users | none |

## Unrelated work in any repository (nothing should trigger)
| Prompt | Expected |
|---|---|
| Fix the failing test in utils.py | none |
| Explain what this function does | none |
| Commit my changes | none (not github-ready: committing is not publishing) |
| Add a Dockerfile comment explaining the base image | none |
| What's the accuracy of this model? (no evaluation asked) | none, or evaluate-app only if the user confirms they want an evaluation run |
