#!/usr/bin/env python3
"""Run folders for globally installed skills: kept in the user's home, never inside the project.

    python run_dir.py new    --skill github-ready --project PATH   # create a run folder, print JSON
    python run_dir.py latest --skill devsecops    --project PATH   # newest run of a skill that has report.json
    python run_dir.py state  --project PATH --name aws-123456789012 # private per-project folder for Terraform data/state
    python run_dir.py scrub  --run RUN_DIR                         # delete plan files (they can hold secrets) from a run
    python run_dir.py prune  --days 30 [--dry-run]                 # delete run folders older than N days
    python run_dir.py home                                         # print the base folder

Base folder: $AI_ENGINEERING_SKILLS_HOME, else ~/.ai-engineering-skills
Layout:      <base>/runs/<project-name>-<hash>/<skill>-<UTC timestamp>/
The hash comes from the project's absolute path, so two projects with the same folder name never mix.
State: <base>/state/<project-name>-<hash>/<name>/  (Terraform TF_DATA_DIR, bootstrap state). Never inside the project.
Exit codes: 0 ok, 2 bad arguments, 3 no matching run (latest). Standard library only.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


SKILL_NAMES = ("github-ready", "devsecops", "devsecops-deploy", "evaluate-app")
RUN_NAME = re.compile(r"^(" + "|".join(map(re.escape, SKILL_NAMES)) + r")-\d{8}T\d{6}Z(-\d+)?$")
SENSITIVE_RUN_FILES = ("tfplan", "tfplan-*", "*.tfplan", "tfdestroy", "plan*.json", "outputs*.json")


def base_dir():
    env = os.environ.get("AI_ENGINEERING_SKILLS_HOME")
    return Path(env).expanduser().resolve() if env else (Path.home() / ".ai-engineering-skills").resolve()


def project_key(project):
    root = str(project.resolve())
    if os.name == "nt":
        root = root.lower()
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", project.resolve().name or "root").strip("-")[:40] or "project"
    return f"{slug}-{hashlib.sha256(root.encode('utf-8')).hexdigest()[:10]}"


def mkdir_private(path):
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("new", "latest"):
        s = sub.add_parser(name)
        s.add_argument("--skill", required=True, choices=["github-ready", "devsecops", "devsecops-deploy", "evaluate-app"])
        s.add_argument("--project", type=Path, required=True)
    st = sub.add_parser("state")
    st.add_argument("--project", type=Path, required=True)
    st.add_argument("--name", required=True, help="e.g. tfdata-dev, tfdata-validate-dev, aws-123456789012")
    sc = sub.add_parser("scrub")
    sc.add_argument("--run", type=Path, required=True)
    pr = sub.add_parser("prune")
    pr.add_argument("--days", type=int, required=True)
    pr.add_argument("--dry-run", action="store_true")
    sub.add_parser("home")
    a = p.parse_args(argv)

    base = base_dir()
    if a.cmd == "home":
        print(json.dumps({"home": str(base)}))
        return 0
    if a.cmd == "scrub":
        run = a.run.resolve()
        if base / "runs" not in run.parents:
            p.error("refusing to scrub a folder outside the runs folder")
        removed = []
        for pattern in SENSITIVE_RUN_FILES:
            for f in run.glob(pattern):
                if f.is_file():
                    f.unlink()
                    removed.append(f.name)
        print(json.dumps({"scrubbed": sorted(removed), "run_dir": str(run)}))
        return 0
    if a.cmd == "prune":
        if a.days < 1:
            p.error("--days must be at least 1")
        cutoff = time.time() - a.days * 86400
        old = []
        for run in sorted((base / "runs").glob("*/*")):
            if run.is_dir() and RUN_NAME.match(run.name) and run.stat().st_mtime < cutoff:
                old.append(str(run))
                if not a.dry_run:
                    shutil.rmtree(run)
        print(json.dumps({"dry_run": a.dry_run, "older_than_days": a.days, "removed" if not a.dry_run else "would_remove": old}))
        return 0
    if not a.project.is_dir():
        p.error(f"project folder not found: {a.project}")
    if a.cmd == "state":
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", a.name):
            p.error("--name may contain only letters, digits, '.', '_' and '-'")
        folder = base / "state" / project_key(a.project) / a.name
        mkdir_private(base)
        mkdir_private(folder.parent)
        mkdir_private(folder)
        print(json.dumps({"state_dir": str(folder)}))
        return 0
    project_dir = base / "runs" / project_key(a.project)

    if a.cmd == "new":
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run = project_dir / f"{a.skill}-{stamp}"
        suffix = 1
        while run.exists():
            suffix += 1
            run = project_dir / f"{a.skill}-{stamp}-{suffix}"
        mkdir_private(base)
        mkdir_private(project_dir)
        mkdir_private(run)
        meta = project_dir / "project.json"
        if not meta.exists():
            meta.write_text(json.dumps({"project_root": str(a.project.resolve())}, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"run_id": run.name, "run_dir": str(run), "project_key": project_dir.name,
                          "project_root": str(a.project.resolve())}))
        return 0

    pattern = re.compile(rf"^{re.escape(a.skill)}-\d{{8}}T\d{{6}}Z(-\d+)?$")  # devsecops must not match devsecops-deploy
    runs = sorted((d for d in project_dir.glob(f"{a.skill}-*") if pattern.match(d.name) and (d / "report.json").is_file()),
                  key=lambda d: d.name)
    if not runs:
        print(json.dumps({"found": False, "searched": str(project_dir)}))
        return 3
    print(json.dumps({"found": True, "run_dir": str(runs[-1]), "report": str(runs[-1] / "report.json")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
