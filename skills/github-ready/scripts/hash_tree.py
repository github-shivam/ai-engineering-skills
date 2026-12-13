#!/usr/bin/env python3
"""Deterministic SHA-256 of files under one or more paths. Standard library only.

    python hash_tree.py PATH [PATH ...] [--exclude GLOB ...]

Prints JSON: {"files": {"rel/path": "sha256", ...}, "tree_sha256": "..."}.
tree_sha256 changes if any file's path or content changes. Used to prove that what was
validated is what gets deployed or published.

Always excluded: Terraform working data and state, plan files, caches, and user-specific
values files (*.tfvars except *.example.tfvars, backend.*.hcl). Values files are covered by the
plan hash at deploy time instead, so filling them in does not invalidate a validation.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import sys
from pathlib import Path

DEFAULT_EXCLUDES = [".terraform/*", "*/.terraform/*", "*.tfstate", "*.tfstate.*", "tfplan", "*.tfplan", "tfplan-*",
                    "__pycache__/*", "*/__pycache__/*", "backend.*.hcl", "*/backend.*.hcl"]


def is_user_values_file(rel):
    name = rel.rsplit("/", 1)[-1]
    return name.endswith(".tfvars") and not name.endswith(".example.tfvars")


def file_sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("paths", nargs="+", type=Path)
    p.add_argument("--base", type=Path, default=Path.cwd(), help="paths in output are relative to this")
    p.add_argument("--exclude", action="append", default=[])
    a = p.parse_args(argv)
    base = a.base.resolve()
    excludes = DEFAULT_EXCLUDES + a.exclude
    files = {}
    for root in a.paths:
        root = root.resolve()
        if not root.exists():
            print(f"path not found: {root}", file=sys.stderr)
            return 2
        candidates = [root] if root.is_file() else [Path(d) / f for d, _, fs in os.walk(root, followlinks=False) for f in fs]
        for f in candidates:
            if f.is_symlink() or not f.is_file():
                continue
            try:
                rel = f.relative_to(base).as_posix()
            except ValueError:
                rel = f.as_posix()
            if any(fnmatch.fnmatch(rel, pat) for pat in excludes) or is_user_values_file(rel):
                continue
            files[rel] = file_sha(f)
    tree = hashlib.sha256("".join(f"{k}\0{v}\n" for k, v in sorted(files.items())).encode()).hexdigest()
    json.dump({"files": dict(sorted(files.items())), "tree_sha256": tree}, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
