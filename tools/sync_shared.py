#!/usr/bin/env python3
"""Copy files from shared/ into every skill so each skill package stays self-contained.

    python tools/sync_shared.py          # copy
    python tools/sync_shared.py --check  # exit 1 if any copy differs (used in CI)
"""
import argparse
import hashlib
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SKILLS = ("github-ready", "devsecops", "devsecops-deploy", "evaluate-app")
MAPPING = {
    "shared/safety-contract.md": "references/safety-contract.md",
    "shared/report-schema.json": "references/report-schema.json",
    "shared/preflight.py": "scripts/preflight.py",
    "shared/hash_tree.py": "scripts/hash_tree.py",
    "shared/run_dir.py": "scripts/run_dir.py",
    "shared/targets.example.json": ("assets/targets.example.json", ("devsecops", "devsecops-deploy")),
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    drift = []
    for skill in SKILLS:
        for src_rel, target in MAPPING.items():
            dst_rel, only = target if isinstance(target, tuple) else (target, SKILLS)
            if skill not in only:
                continue
            src, dst = REPO / src_rel, REPO / "skills" / skill / dst_rel
            if sha(src) == sha(dst):
                continue
            if a.check:
                drift.append(str(dst.relative_to(REPO)))
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dst)
                print(f"synced {dst.relative_to(REPO)}")
    if drift:
        print("Out of sync with shared/ (run tools/sync_shared.py):\n  " + "\n  ".join(drift))
        return 1
    if a.check:
        print("All shared files in sync.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
