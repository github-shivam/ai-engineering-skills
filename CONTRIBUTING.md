# Contributing

## Ground rules
1. **Safety first.** A change that lets any skill reach an L3 action with less user involvement than today will not be merged. Read `shared/safety-contract.md` first.
2. **Edit shared files in `shared/` only**, then run `python tools/sync_shared.py`. CI fails if copies drift.
3. **Scripts**: Python 3.9+, standard library only, never execute project code, JSON output, documented exit codes, a unit test for every behaviour.
4. **SKILL.md**: the description must say when to use the skill and include a "Not for" clause. Steps must be ordered and checkable. Scripts are referenced as `"$SKILL_DIR/scripts/..."`. Put long detail in `references/` so it loads only when needed.
5. **No invented facts**: no hard-coded prices, model names, action SHAs or service availability claims without a source.

## Before opening a pull request
```bash
python tools/sync_shared.py --check
python -m unittest discover -s tests -v
```
If you changed a SKILL.md, also run the relevant rows of `tests/trigger-prompts.md` and `tests/fixtures/EXPECTED.md` on at least one agent, and say which in the PR.

## Versioning
Bump `metadata.version` in every changed SKILL.md and add a CHANGELOG entry. Breaking changes to flags, outputs or the safety contract are a major version.
