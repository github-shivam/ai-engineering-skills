#!/usr/bin/env python3
"""Install the skills into each agent's personal skills folder. Standard library only, Python 3.9+.

    python install.py                      # install missing skills; never touch existing different ones
    python install.py --check              # verify installed copies match this folder (exit 1 if not)
    python install.py --upgrade            # replace different copies, after moving the old copy to a backup
    python install.py --dry-run            # show what would happen
    python install.py --platform claude --skills github-ready evaluate-app
    python install.py --doctor             # check prerequisites (tools on PATH) for each skill

Prerequisites: Python 3.9+ only for the skills' own scripts (no pip packages). External tools per
skill are listed in PREREQUISITES below and in README.md; --doctor checks which ones you have.

Nothing is ever deleted: an upgrade renames the old folder to <skills root>/.backup/<name>-<timestamp>.
"""
import argparse
import hashlib
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent
SKILLS_DIR = BASE / "skills"
ROOTS = {
    "codex": ".agents/skills",   # Codex personal skills
    "claude": ".claude/skills",  # Claude Code personal skills
    "kiro": ".kiro/skills",      # Kiro personal skills (verify against current Kiro docs)
}
IGNORE = ("__pycache__", ".DS_Store")

# Single source of truth for prerequisites. "required": the skill cannot do its main job without it.
# "recommended": missing means those checks are reported as skipped and the verdict is at best INCOMPLETE.
# Python packages: none. Every script in this repository uses the standard library only.
PREREQUISITES = {
    "all skills": {
        "required": {"git": "https://git-scm.com/downloads"},
        "recommended": {},
    },
    "github-ready": {
        "required": {"gitleaks": "https://github.com/gitleaks/gitleaks (secret scans can never be skipped)"},
        "recommended": {"gh": "https://cli.github.com (needed for --publish)",
                        "osv-scanner|trivy": "dependency scan: https://google.github.io/osv-scanner or https://trivy.dev",
                        "actionlint": "https://github.com/rhysd/actionlint", "zizmor": "https://github.com/zizmorcore/zizmor",
                        "docker|podman": "sandbox for running tests of code you didn't write"},
    },
    "devsecops": {
        "required": {"terraform": "https://developer.hashicorp.com/terraform/install (1.10 or newer)"},
        "recommended": {"tflint": "https://github.com/terraform-linters/tflint", "trivy|checkov": "IaC security scan",
                        "hadolint": "https://github.com/hadolint/hadolint", "actionlint": "https://github.com/rhysd/actionlint",
                        "zizmor": "https://github.com/zizmorcore/zizmor", "infracost": "https://www.infracost.io (cost estimates)"},
    },
    "devsecops-deploy": {
        "required": {"terraform": "1.10 or newer", "docker|podman": "image build",
                     "aws|gcloud|az": "the CLI for your cloud, logged in as a non-root identity"},
        "recommended": {"trivy": "image vulnerability and secret scan (missing = scan skipped, shown in the confirmation)",
                        "infracost": "cost estimate", "kubectl": "only for eks, gke-autopilot, aks"},
    },
    "evaluate-app": {
        "required": {},
        "recommended": {"docker|podman": "sandbox for running an app you didn't write",
                        "judge endpoint": "any OpenAI-compatible model API (local Ollama/vLLM/LM Studio or hosted) for judged metrics"},
    },
}


def tool_present(spec):
    """'a|b' is satisfied by either tool. Entries that are not commands (e.g. 'judge endpoint') are informational."""
    if " " in spec:
        return None
    return any(shutil.which(t) for t in spec.split("|"))


def terraform_version():
    if not shutil.which("terraform"):
        return None
    try:
        import json
        import subprocess
        r = subprocess.run(["terraform", "version", "-json"], capture_output=True, text=True, timeout=30)
        return json.loads(r.stdout).get("terraform_version")
    except Exception:
        return "unknown"


def doctor(skills):
    missing_required = 0
    py = sys.version_info
    print(f"python       {py.major}.{py.minor}.{py.micro}  {'ok' if py >= (3, 9) else 'TOO OLD (need 3.9+)'}")
    if py < (3, 9):
        missing_required += 1
    tf = terraform_version()
    if tf:
        parts = [int(x) for x in tf.split(".")[:2] if x.isdigit()] if tf != "unknown" else []
        ok = len(parts) == 2 and tuple(parts) >= (1, 10)
        print(f"terraform    {tf}  {'ok' if ok else 'need 1.10 or newer for devsecops / devsecops-deploy'}")
    print("python packages: none needed (standard library only)\n")
    for group, needs in PREREQUISITES.items():
        if group != "all skills" and group not in skills:
            continue
        print(f"[{group}]")
        for level in ("required", "recommended"):
            for tool, hint in needs[level].items():
                present = tool_present(tool)
                mark = "info   " if present is None else ("ok     " if present else ("MISSING" if level == "required" else "missing"))
                if present is False and level == "required":
                    missing_required += 1
                print(f"  {mark} {level:11} {tool:18} {hint}")
        print()
    print("Required tools missing: none" if not missing_required else f"Required tools missing: {missing_required}")
    return 1 if missing_required else 0


def available_skills():
    return sorted(p.name for p in SKILLS_DIR.iterdir() if (p / "SKILL.md").is_file())


def digest(folder):
    out = {}
    for f in sorted(folder.rglob("*")):
        if f.is_file() and not any(part in IGNORE for part in f.parts):
            out[f.relative_to(folder).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def diff_summary(src, dst):
    a, b = digest(src), digest(dst)
    changed = sorted(k for k in a if k in b and a[k] != b[k])
    added = sorted(set(a) - set(b))
    removed = sorted(set(b) - set(a))
    return changed, added, removed


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--platform", choices=["all", *ROOTS], default="all")
    p.add_argument("--skills", nargs="+", help="subset of skills to act on (default: all)")
    p.add_argument("--home", type=Path, default=Path.home())
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--upgrade", action="store_true")
    mode.add_argument("--doctor", action="store_true", help="check prerequisites and exit")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)

    names = available_skills()
    if a.skills:
        unknown = sorted(set(a.skills) - set(names))
        if unknown:
            p.error(f"unknown skills: {unknown}; available: {names}")
        names = [n for n in names if n in a.skills]
    if a.doctor:
        return doctor(names)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    problems = 0
    for platform, rel in ROOTS.items():
        if a.platform not in ("all", platform):
            continue
        root = a.home / rel
        for name in names:
            src, dst = SKILLS_DIR / name, root / name
            exists = dst.exists() or dst.is_symlink()
            if dst.is_symlink():
                status = "SKIPPED (destination is a symlink; manage it yourself)"
                problems += 1
            elif exists and dst.is_dir() and digest(src) == digest(dst):
                status = "VERIFIED"
            elif a.check:
                status = "MISSING" if not exists else "DIFFERENT"
                problems += 1
            elif exists and not a.upgrade:
                changed, added, removed = diff_summary(src, dst) if dst.is_dir() else ([], [], [])
                status = (f"DIFFERENT, left untouched (changed {len(changed)}, new {len(added)}, "
                          f"only-in-installed {len(removed)}). Re-run with --upgrade to replace it")
                problems += 1
            elif a.dry_run:
                status = "WOULD UPGRADE" if exists else "WOULD INSTALL"
            else:
                if exists:
                    backup = root / ".backup" / f"{name}-{stamp}"
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(dst, backup)
                    note = f"UPGRADED (previous copy moved to {backup})"
                else:
                    note = "INSTALLED"
                root.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*IGNORE))
                if digest(src) == digest(dst):
                    status = note
                else:
                    status = "VERIFY FAILED after copy"
                    problems += 1
            print(f"{platform:6} {name:18} {dst}  {status}")
    if not a.check and not a.dry_run and problems == 0:
        print("\nRestart your agent sessions so they pick up the skills.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
