#!/usr/bin/env python3
"""Summarise a Terraform plan and block destructive or privilege-changing actions.

    python plan_guard.py --plan-file tfplan --chdir infra/terraform/envs/dev [--allow-replace ADDR ...]
                         [--expect-var image=REGISTRY@sha256:... --expect-var compute=ecs-fargate ...]

The plan is read with `terraform show -json` in memory: the JSON form of a plan can contain
sensitive values in plain text, so it is never written to disk. (--plan-json exists for tests.)
Only deploy-interface variables can be checked with --expect-var, and only their values are printed.

Exit codes:
  0  safe to present for confirmation
  3  blocked: delete/replace not explicitly allowed, unknown action, or an --expect-var mismatch
  2  input error
Output is JSON with counts, addresses and the SHA-256 of the binary plan file.
Standard library only.
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

EXPECTABLE = {"image", "migration_image", "compute", "cpu_architecture", "region", "environment"}
PRIVILEGE = re.compile(
    r"(^|\.)(aws_iam_|aws_organizations_|google_.*iam_|google_service_account|google_organization_|"
    r"azurerm_role_|azuread_|azurerm_user_assigned_identity|azurerm_federated_identity_credential)"
)


def classify(actions):
    actions = list(actions or [])
    if actions in (["delete", "create"], ["create", "delete"]):
        return "replace"
    if actions == ["delete"]:
        return "delete"
    if actions == ["create"]:
        return "create"
    if actions == ["update"]:
        return "update"
    if actions == ["read"]:
        return "read"
    if actions in (["no-op"], []):
        return "no-op"
    return "other:" + "+".join(actions)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--plan-file", type=Path, required=True)
    p.add_argument("--chdir", type=Path, help="Terraform root module the plan belongs to")
    p.add_argument("--terraform", default="terraform")
    p.add_argument("--plan-json", type=Path, help="pre-rendered plan JSON (tests only)")
    p.add_argument("--allow-replace", action="append", default=[], help="resource address explicitly approved for delete/replace")
    p.add_argument("--expect-var", action="append", default=[], metavar="NAME=VALUE",
                   help="the plan's input variable NAME must equal VALUE exactly (repeatable)")
    a = p.parse_args(argv)
    expected = {}
    for item in a.expect_var:
        if "=" not in item:
            print(json.dumps({"error": f"--expect-var needs NAME=VALUE, got {item!r}"}))
            return 2
        name, value = item.split("=", 1)
        if name not in EXPECTABLE:
            print(json.dumps({"error": f"--expect-var only accepts deploy-interface variables {sorted(EXPECTABLE)}"}))
            return 2
        expected[name] = value
    if not a.plan_json and not a.chdir:
        print(json.dumps({"error": "give --chdir (normal use) or --plan-json (tests)"}))
        return 2
    try:
        plan_sha = hashlib.sha256(a.plan_file.read_bytes()).hexdigest()
        if a.plan_json:
            plan = json.loads(a.plan_json.read_text(encoding="utf-8"))
        else:
            r = subprocess.run([a.terraform, f"-chdir={a.chdir}", "show", "-json", str(a.plan_file.resolve())],
                               capture_output=True, text=True, timeout=300)
            if r.returncode != 0:
                print(json.dumps({"error": "terraform show failed", "stderr_tail": r.stderr.strip()[-500:]}))
                return 2
            plan = json.loads(r.stdout)
            del r
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}"}))
        return 2

    counts, by_kind, privilege = {}, {}, []
    for rc in plan.get("resource_changes", []) or []:
        kind = classify((rc.get("change") or {}).get("actions"))
        addr = rc.get("address", "?")
        counts[kind] = counts.get(kind, 0) + 1
        by_kind.setdefault(kind, []).append(addr)
        if kind not in ("no-op", "read") and PRIVILEGE.search(rc.get("type", "")):
            privilege.append({"address": addr, "action": kind})

    variables = {k: (v or {}).get("value") for k, v in (plan.get("variables") or {}).items() if k in EXPECTABLE}
    mismatches = [{"variable": k, "expected": v, "actual": variables.get(k)}
                  for k, v in expected.items() if variables.get(k) != v]

    destructive = sorted(by_kind.get("delete", []) + by_kind.get("replace", []))
    unapproved = [x for x in destructive if x not in set(a.allow_replace)]
    unknown = [k for k in counts if k.startswith("other:")]
    result = {
        "plan_sha256": plan_sha,
        "terraform_version": plan.get("terraform_version"),
        "counts": dict(sorted(counts.items())),
        "destructive": destructive,
        "unapproved_destructive": unapproved,
        "privilege_changes": privilege,
        "unknown_actions": unknown,
        "output_changes": sorted((plan.get("output_changes") or {}).keys()),
        "deploy_variables": dict(sorted(variables.items())),
        "var_mismatches": mismatches,
        "blocked": bool(unapproved or unknown or mismatches),
    }
    plan = None  # drop the in-memory plan (may hold sensitive values)
    print(json.dumps(result, indent=2))
    return 3 if result["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
