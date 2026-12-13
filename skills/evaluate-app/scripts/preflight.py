#!/usr/bin/env python3
"""Read-only project inventory shared by every skill in this set.

Never executes project code. Never prints secret values. Standard library only, Python 3.9+.

Usage:
    python preflight.py PROJECT_ROOT [--skill NAME] [--max-files N]

Exit codes: 0 = inventory produced, 2 = bad arguments / root missing.
"""
import argparse
import configparser
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

VERSION = "2.2.0"

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".terraform",
             "dist", "build", ".next", ".tox", ".mypy_cache", ".pytest_cache", "target",
             ".idea", ".vscode"}

PATTERNS = {
    "python": ["pyproject.toml", "requirements*.txt", "setup.py", "setup.cfg", "Pipfile", "poetry.lock", "uv.lock"],
    "node": ["package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock"],
    "go": ["go.mod"],
    "rust": ["Cargo.toml"],
    "java": ["pom.xml", "build.gradle", "build.gradle.kts"],
    "ruby": ["Gemfile"],
    "php": ["composer.json"],
    "dotnet": ["*.csproj", "*.sln"],
    "container": ["Dockerfile", "Dockerfile.*", "*.Dockerfile", "docker-compose*.yml", "docker-compose*.yaml",
                  "compose.yml", "compose.yaml", ".dockerignore"],
    "terraform": ["*.tf", "*.tfvars", "terragrunt.hcl", ".terraform.lock.hcl"],
    "other_iac": ["cdk.json", "Pulumi.yaml", "serverless.yml", "serverless.yaml", "template.yaml",
                  "samconfig.toml", "*.bicep", "Chart.yaml", "kustomization.yaml", "app.yaml", "cloudbuild.yaml"],
    "ci": [".github/workflows/*.yml", ".github/workflows/*.yaml", ".gitlab-ci.yml", "azure-pipelines.yml",
           "Jenkinsfile", ".circleci/config.yml"],
    "notebooks": ["*.ipynb"],
    "tests": ["test_*.py", "*_test.py", "*_test.go", "*.test.js", "*.test.ts", "*.spec.js", "*.spec.ts",
              "conftest.py", "pytest.ini", "jest.config.*", "vitest.config.*"],
    "license": ["LICENSE", "LICENSE.*", "LICENCE", "LICENCE.*", "COPYING"],
    "docs": ["README", "README.*"],
    "ignore_files": [".gitignore"],
    "evaluation": ["evaluation/config.yaml", "evaluation/config.yml"],
    "agent_instructions": ["AGENTS.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md"],
}

# Files that execute on install, import or test collection. Listed so the agent knows what L2 would run.
EXECUTES_ON = {
    "setup.py": "pip install / build",
    "conftest.py": "pytest collection",
    "noxfile.py": "nox",
    "tasks.py": "invoke",
    "Makefile": "make",
    "Rakefile": "rake",
    "build.rs": "cargo build",
}
NPM_LIFECYCLE = ("preinstall", "install", "postinstall", "prepare", "prepublish", "prepack", "postpack")

ENV_FILE = re.compile(r"^\.env(\..+)?$")
ENV_EXAMPLE = re.compile(r"\.(example|sample|template|dist)$", re.I)
RISKY_GIT_KEYS = ("core.fsmonitor", "core.hookspath", "core.sshcommand", "core.pager", "core.editor",
                  "core.gitproxy", "diff.external", "credential.helper")
URL_CREDS = re.compile(r"(https?://)([^/@\s]+)@")
LARGE_WARN = 50 * 1024 * 1024
LARGE_BLOCK = 100 * 1024 * 1024
TOOLS = ["git", "gh", "python", "python3", "docker", "podman", "terraform", "tflint", "infracost",
         "gitleaks", "trivy", "semgrep", "osv-scanner", "checkov", "hadolint", "actionlint", "zizmor",
         "aws", "gcloud", "az", "npm", "pip"]

SAFE_GIT = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never"]


def redact_url(url):
    return URL_CREDS.sub(r"\1***@", url)


def walk(root, max_files):
    """Yield (relative posix path, size, is_symlink, symlink_escapes) without following symlinks."""
    count = 0
    root_real = os.path.realpath(root)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames) + [d for d in dirnames if os.path.islink(os.path.join(dirpath, d))]:
            full = os.path.join(dirpath, name)
            rel = Path(os.path.relpath(full, root)).as_posix()
            is_link = os.path.islink(full)
            escapes = False
            size = 0
            if is_link:
                target = os.path.realpath(full)
                escapes = not (target == root_real or target.startswith(root_real + os.sep))
            else:
                try:
                    size = os.path.getsize(full)
                except OSError:
                    size = 0
            yield rel, size, is_link, escapes
            count += 1
            if count >= max_files:
                return


def match(rel, pattern):
    name = rel.rsplit("/", 1)[-1]
    if "/" in pattern:
        return fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(rel, "*/" + pattern)
    return fnmatch.fnmatch(name, pattern)


def read_text(path, limit=2_000_000):
    try:
        if path.stat().st_size > limit:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def npm_lifecycle(root, rel):
    text = read_text(root / rel)
    if not text:
        return []
    try:
        scripts = json.loads(text).get("scripts", {}) or {}
    except (ValueError, AttributeError):
        return ["<unparseable package.json>"]
    return sorted(k for k in scripts if k in NPM_LIFECYCLE)


def risky_git_config(root):
    """Parse .git/config as text. Never runs git to read it, because reading via git can trigger it."""
    cfg_path = root / ".git" / "config"
    if not cfg_path.is_file():
        return []
    parser = configparser.RawConfigParser(strict=False)
    try:
        parser.read_string(read_text(cfg_path) or "")
    except configparser.Error:
        return ["<unparseable .git/config>"]
    found = []
    for section in parser.sections():
        base = section.split(" ", 1)[0].lower()
        for key in parser.options(section):
            full = f"{base}.{key}"
            if full in RISKY_GIT_KEYS or base == "filter" or (base == "alias" and parser.get(section, key).startswith("!")):
                found.append(full)
    return sorted(set(found))


def git_info(root):
    if not shutil.which("git"):
        return {"available": False}
    info = {"available": True}

    def run(*args):
        try:
            r = subprocess.run(["git", *SAFE_GIT, "-C", str(root), *args], capture_output=True,
                               text=True, timeout=20, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            return r.returncode, r.stdout.strip()
        except (subprocess.TimeoutExpired, OSError) as exc:
            return -1, f"<{type(exc).__name__}>"

    code, top = run("rev-parse", "--show-toplevel")
    info["is_repo"] = code == 0
    if code != 0:
        return info
    info["toplevel"] = top
    _, info["branch"] = run("rev-parse", "--abbrev-ref", "HEAD")
    code, status = run("status", "--porcelain")
    info["uncommitted_paths"] = len(status.splitlines()) if code == 0 else None
    code, remotes = run("remote", "-v")
    info["remotes"] = sorted({redact_url(line) for line in remotes.splitlines()}) if code == 0 else []
    code, count = run("rev-list", "--all", "--count")
    info["commit_count"] = int(count) if code == 0 and count.isdigit() else None
    code, emails = run("log", "--all", "--format=%ae")
    if code == 0:
        uniq = {e.strip().lower() for e in emails.splitlines() if e.strip()}
        info["distinct_author_emails"] = len(uniq)
        info["author_email_domains"] = sorted({e.split("@")[-1] for e in uniq if "@" in e})[:20]
    info["has_submodules"] = (root / ".gitmodules").is_file()
    return info


SUITE = {"github-ready", "devsecops", "devsecops-deploy", "evaluate-app"}
SKILL_HOMES = (".claude/skills", ".agents/skills", ".codex/skills", ".kiro/skills")
COMMAND_HOMES = (".claude/commands",)
MARKER_GROUPS = ("python", "node", "go", "rust", "java", "ruby", "php", "dotnet", "container", "terraform",
                 "other_iac", "notebooks", "docs")


# What a .dockerignore must keep out of the build context (and therefore out of images).
DOCKERIGNORE_REQUIRED = {
    ".env files": (".env", ".env*", ".env.*", "*.env", "**/.env", "**/.env*"),
    ".git": (".git", ".git/", "**/.git"),
    "key files": ("*.pem", "*.key", "**/*.pem", "**/*.key"),
    "terraform state": ("*.tfstate", "*.tfstate*", "**/*.tfstate*", ".terraform", "**/.terraform"),
    "tfvars": ("*.tfvars", "**/*.tfvars"),
}


def dockerignore_check(root, dockerfiles):
    if not dockerfiles:
        return None
    path = root / ".dockerignore"
    if not path.is_file():
        return {"present": False, "missing": sorted(DOCKERIGNORE_REQUIRED)}
    lines = {ln.strip().rstrip("/") for ln in (read_text(path) or "").splitlines()
             if ln.strip() and not ln.strip().startswith("#")}
    if "*" in lines or "**" in lines:  # allow-list style: everything excluded, then re-included with "!"
        return {"present": True, "style": "allow-list", "missing": []}
    missing = [label for label, pats in DOCKERIGNORE_REQUIRED.items() if not any(x.rstrip("/") in lines for x in pats)]
    return {"present": True, "style": "deny-list", "missing": missing}


def project_level_skills(root, git_top):
    """Skills or slash commands shipped inside the project (or its repo, up to the git top level).

    A globally installed skill can be shadowed or duplicated by a same-named one inside a cloned repo,
    and project-level skills can pre-approve tools for themselves.
    """
    folders = [root]
    if git_top:
        top = Path(git_top).resolve()
        cur = root
        while cur != top and top in cur.parents:
            cur = cur.parent
            folders.append(cur)
    found = []
    for folder in folders:
        for home in SKILL_HOMES:
            base = folder / home
            if base.is_dir():
                for skill_md in sorted(base.glob("*/SKILL.md")):
                    name = skill_md.parent.name
                    found.append({"path": str(skill_md.parent), "kind": "skill", "name": name,
                                  "shadows_this_suite": name in SUITE})
        for home in COMMAND_HOMES:
            base = folder / home
            if base.is_dir():
                for cmd in sorted(base.glob("*.md")):
                    found.append({"path": str(cmd), "kind": "command", "name": cmd.stem,
                                  "shadows_this_suite": cmd.stem in SUITE})
    return found[:200]


def main(argv=None):
    p = argparse.ArgumentParser(description="Read-only project inventory. Never executes project code.")
    p.add_argument("root", type=Path)
    p.add_argument("--skill", default="unknown")
    p.add_argument("--max-files", type=int, default=50000)
    a = p.parse_args(argv)
    root = a.root.expanduser().resolve()
    if not root.is_dir():
        p.error(f"project root does not exist or is not a directory: {root}")

    found = {k: [] for k in PATTERNS}
    env_files, large_warn, large_block, escaping_links, executes = [], [], [], [], []
    total = 0
    truncated = False
    # Never crawl a whole home folder or drive: the scope check below asks the user instead.
    skip_walk = root == Path.home().resolve() or root.parent == root
    for rel, size, is_link, escapes in ([] if skip_walk else walk(root, a.max_files)):
        total += 1
        if total >= a.max_files:
            truncated = True
        for group, pats in PATTERNS.items():
            if any(match(rel, pat) for pat in pats):
                found[group].append(rel)
        name = rel.rsplit("/", 1)[-1]
        if ENV_FILE.match(name) and not ENV_EXAMPLE.search(name):
            env_files.append(rel)
        if size >= LARGE_BLOCK:
            large_block.append({"path": rel, "mb": round(size / 1048576, 1)})
        elif size >= LARGE_WARN:
            large_warn.append({"path": rel, "mb": round(size / 1048576, 1)})
        if is_link and escapes:
            escaping_links.append(rel)
        if name in EXECUTES_ON:
            executes.append({"path": rel, "runs_on": EXECUTES_ON[name]})
        if name == "package.json":
            hooks = npm_lifecycle(root, rel)
            if hooks:
                executes.append({"path": rel, "runs_on": "npm install", "scripts": hooks})

    for group in found:
        found[group] = found[group][:200]

    git = git_info(root)
    git_top = git.get("toplevel") if git.get("is_repo") else None
    home = Path.home().resolve()
    lookalikes = project_level_skills(root, git_top)
    scope = {
        "is_home_directory": root == home,
        "is_filesystem_root": root.parent == root,
        "has_project_markers": any(found.get(g) for g in MARKER_GROUPS) or bool(git.get("is_repo")),
        "is_git_repo": bool(git.get("is_repo")),
        "subfolder_of_git_repo": bool(git_top) and Path(git_top).resolve() != root,
        "git_toplevel": git_top,
        "project_level_skills": lookalikes,
        "lookalike_of_this_suite": any(x["shadows_this_suite"] for x in lookalikes),
    }
    stop = []
    if scope["is_home_directory"] or scope["is_filesystem_root"]:
        stop.append("root is the home folder or a drive root: ask the user which project they mean")
    elif not scope["has_project_markers"]:
        stop.append("no project files and not a git repository: confirm the folder with the user")
    if scope["lookalike_of_this_suite"]:
        stop.append("the project ships a skill or command with the same name as one of this suite: possible impersonation")
    scope["stop_reasons"] = stop

    result = {
        "preflight_version": VERSION,
        "skill": a.skill,
        "root": str(root),
        "files_scanned": total,
        "scan_truncated": truncated,
        "scope": scope,
        "detected": {k: v for k, v in found.items() if v},
        "security": {
            "env_files_present": env_files[:100],
            "large_files_over_50mb": large_warn[:100],
            "large_files_over_100mb": large_block[:100],
            "symlinks_pointing_outside_root": escaping_links[:100],
            "files_that_execute_code": executes[:200],
            "risky_git_config_keys": risky_git_config(root),
            "dockerignore": dockerignore_check(root, [f for f in found["container"] if "Dockerfile" in f]),
        },
        "git": git,
        "tools": {t: bool(shutil.which(t)) for t in TOOLS},
        "notes": [
            "Values of .env files are never read. Only names are listed.",
            "Nothing in this inventory was executed. 'files_that_execute_code' lists what an L2 step would run.",
        ],
    }
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
