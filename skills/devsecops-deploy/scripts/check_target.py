#!/usr/bin/env python3
"""Allow a deploy only to a target the user registered as dev or sandbox.

    python check_target.py --targets ~/.ai-engineering-skills/targets.json --cloud aws --id 123456789012 --region eu-west-1

--id is the identity the cloud CLI actually reports (not what the user typed).
Exit codes: 0 allowed, 3 refused, 2 input error. Standard library only.
"""
import argparse
import json
import sys
from pathlib import Path

ALLOWED_ENVS = {"dev", "sandbox"}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--targets", type=Path, required=True)
    p.add_argument("--cloud", required=True, choices=["aws", "gcp", "azure"])
    p.add_argument("--id", required=True)
    p.add_argument("--region", default=None)
    a = p.parse_args(argv)
    try:
        data = json.loads(a.targets.read_text(encoding="utf-8"))
        targets = data["targets"]
        assert isinstance(targets, list)
    except (OSError, ValueError, KeyError, AssertionError) as exc:
        print(json.dumps({"allowed": False, "reason": f"cannot read targets file: {type(exc).__name__}"}))
        return 2

    ids_for_other_envs = [t for t in targets if str(t.get("id")) == a.id and t.get("env") not in ALLOWED_ENVS]
    if ids_for_other_envs:
        print(json.dumps({"allowed": False, "reason": f"id is registered as env '{ids_for_other_envs[0].get('env')}', which this skill never deploys to"}))
        return 3

    for t in targets:
        if str(t.get("id")) == a.id and t.get("cloud") == a.cloud and t.get("env") in ALLOWED_ENVS:
            if a.region and t.get("region") and t["region"] != a.region:
                print(json.dumps({"allowed": False, "reason": f"region mismatch: registered {t['region']}, requested {a.region}"}))
                return 3
            print(json.dumps({"allowed": True, "target": t}))
            return 0

    print(json.dumps({"allowed": False, "reason": "id not registered as a dev or sandbox target for this cloud"}))
    return 3


if __name__ == "__main__":
    sys.exit(main())
