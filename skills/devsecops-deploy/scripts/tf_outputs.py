#!/usr/bin/env python3
"""Read the deploy-interface outputs of a Terraform root module without exposing secrets.

    python tf_outputs.py --chdir infra/terraform/envs/dev [--terraform terraform]
    python tf_outputs.py --from-json outputs.json      # tests only

`terraform output -json` prints sensitive values in plain text. This script runs it in memory,
keeps only the allow-listed interface outputs, drops any output marked sensitive (and reports
that as an interface error), and prints only those values. Nothing is written to disk.
Uses the caller's environment (TF_DATA_DIR, cloud credentials); never prints it.

Exit codes: 0 ok, 2 terraform failed or bad input, 3 an interface output is marked sensitive.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ALLOWED = ("registry_url", "compute", "cpu_architecture", "current_image", "service_name", "health_url",
           "region", "secret_ids", "migration_job", "cluster_name", "resource_group", "k8s_namespace",
           "state_bucket", "state_backend")


def main(argv=None):
    p = argparse.ArgumentParser()
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--chdir", type=Path)
    src.add_argument("--from-json", type=Path)
    p.add_argument("--terraform", default="terraform")
    a = p.parse_args(argv)

    if a.from_json:
        try:
            raw = json.loads(a.from_json.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": f"{type(exc).__name__}"}))
            return 2
    else:
        try:
            r = subprocess.run([a.terraform, f"-chdir={a.chdir}", "output", "-json"], capture_output=True,
                               text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(json.dumps({"error": f"cannot run terraform: {type(exc).__name__}"}))
            return 2
        if r.returncode != 0:
            # stderr may name resources but never contains output values
            print(json.dumps({"error": "terraform output failed", "stderr_tail": r.stderr.strip()[-500:]}))
            return 2
        try:
            raw = json.loads(r.stdout or "{}")
        except ValueError:
            print(json.dumps({"error": "terraform output was not JSON"}))
            return 2
        del r  # drop the full output (which may contain sensitive values) as early as possible

    values, sensitive_interface, ignored = {}, [], 0
    for name, meta in (raw or {}).items():
        if name not in ALLOWED:
            ignored += 1
            continue
        if isinstance(meta, dict) and meta.get("sensitive"):
            sensitive_interface.append(name)
            continue
        values[name] = meta.get("value") if isinstance(meta, dict) else None
    raw = None

    result = {
        "outputs": values,
        "missing": [n for n in ("registry_url", "compute", "cpu_architecture", "current_image") if n not in values],
        "other_outputs_ignored": ignored,
        "interface_outputs_marked_sensitive": sensitive_interface,
        "first_deploy": not values.get("registry_url"),
    }
    print(json.dumps(result, indent=2))
    return 3 if sensitive_interface else 0


if __name__ == "__main__":
    sys.exit(main())
