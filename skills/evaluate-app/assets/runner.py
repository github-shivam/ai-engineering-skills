#!/usr/bin/env python3
"""Evaluation runner. evaluate-app copies this file to <project>/evaluation/runner.py.

Runs every case of a dataset against the real application, several attempts per case, and writes
one JSON line per attempt in the evaluate-app results schema. Standard library only, Python 3.9+.

CLI app (no shell is used; {question} is replaced inside each argument):
  python evaluation/runner.py --dataset evaluation/datasets/v1/tuning.jsonl \
      --out evaluation/runs/RUN_ID/results.jsonl --run-id RUN_ID \
      --mode cli --command "python -m my_app.cli --json --question {question}"

HTTP app:
  python evaluation/runner.py ... --mode http --url http://localhost:8000/ask \
      --body '{"question": "{question}"}' --header-env "Authorization=EVAL_API_TOKEN"

Map fields of a JSON reply (dotted paths):
  --response-field answer --retrieved-field contexts --citations-field citations --usage-field usage

Safety: HTTP targets must be localhost unless the host is passed with --allow-host. Header values
come from environment variables and are never printed. Questions and answers are never printed
(held-out isolation); only counts are shown. --resume skips attempts already in --out.
"""
import argparse
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def dotted(obj, path):
    if not path:
        return None
    for part in path.split("."):
        if isinstance(obj, dict) and part in obj:
            obj = obj[part]
        elif isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        else:
            return None
    return obj


def fill(template, question):
    if isinstance(template, str):
        return template.replace("{question}", question)
    if isinstance(template, list):
        return [fill(x, question) for x in template]
    if isinstance(template, dict):
        return {k: fill(v, question) for k, v in template.items()}
    return template


def normalise_retrieved(items):
    if not isinstance(items, list):
        return None
    out = []
    for i, it in enumerate(items, 1):
        if isinstance(it, dict):
            out.append({k: it[k] for k in ("doc_id", "chunk_id", "score") if k in it} | {"rank": it.get("rank", i)})
        elif isinstance(it, str):
            out.append({"chunk_id": it, "rank": i})
    return out


def call_cli(args, question, timeout):
    argv = [fill(part, question) for part in args.command_argv]
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"exit code {r.returncode}")
    return r.stdout


def call_http(args, question, timeout):
    body = json.dumps(fill(args.body_obj, question)).encode("utf-8")
    req = urllib.request.Request(args.url, data=body, method="POST", headers={"Content-Type": "application/json"})
    for name, env in args.headers:
        value = os.environ.get(env)
        if value is None:
            raise RuntimeError(f"environment variable {env} is not set")
        req.add_header(name, value)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def run_attempt(args, case, attempt):
    started = time.perf_counter()
    row = {"run_id": args.run_id, "question_id": case["question_id"], "attempt": attempt, "response": None,
           "retrieved": None, "cited_ids": None, "latency_ms": None, "tokens_in": None, "tokens_out": None,
           "cost_usd": None, "error": None, "model_config": args.model_config, "scores": {}, "passed": None}
    try:
        raw = (call_cli if args.mode == "cli" else call_http)(args, case["question"], args.timeout)
        row["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if data is None:
            row["response"] = raw.strip()
        else:
            resp = dotted(data, args.response_field) if args.response_field else data
            row["response"] = resp if isinstance(resp, str) else json.dumps(resp)
            row["retrieved"] = normalise_retrieved(dotted(data, args.retrieved_field))
            cites = dotted(data, args.citations_field)
            row["cited_ids"] = [str(c) for c in cites] if isinstance(cites, list) else None
            usage = dotted(data, args.usage_field) or {}
            if isinstance(usage, dict):
                row["tokens_in"] = usage.get("prompt_tokens", usage.get("input_tokens"))
                row["tokens_out"] = usage.get("completion_tokens", usage.get("output_tokens"))
    except subprocess.TimeoutExpired:
        row["error"] = "Timeout"
    except urllib.error.HTTPError as exc:
        row["error"] = f"HTTPError {exc.code}"
    except Exception as exc:  # record, never invent a response
        row["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    if row["latency_ms"] is None:
        row["latency_ms"] = round((time.perf_counter() - started) * 1000, 1)
    return row


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--run-id", required=True)
    p.add_argument("--mode", choices=["cli", "http"], required=True)
    p.add_argument("--command")
    p.add_argument("--url")
    p.add_argument("--body", default='{"question": "{question}"}')
    p.add_argument("--header-env", action="append", default=[], metavar="Header-Name=ENV_VAR")
    p.add_argument("--allow-host", action="append", default=[])
    p.add_argument("--response-field")
    p.add_argument("--retrieved-field")
    p.add_argument("--citations-field")
    p.add_argument("--usage-field")
    p.add_argument("--model-config", help="JSON file describing model/config versions under test")
    p.add_argument("--attempts", type=int, default=3)
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--limit", type=int)
    p.add_argument("--resume", action="store_true")
    a = p.parse_args(argv)

    if a.mode == "cli":
        if not a.command or "{question}" not in a.command:
            p.error("--command is required and must contain {question}")
        a.command_argv = shlex.split(a.command)
    else:
        if not a.url:
            p.error("--url is required for --mode http")
        host = urlparse(a.url).hostname or ""
        if host not in LOCAL_HOSTS and host not in a.allow_host:
            p.error(f"refusing non-local host {host!r}; pass --allow-host {host} if config.yaml allows it (never production)")
        a.body_obj = json.loads(a.body)
        a.headers = []
        for h in a.header_env:
            if "=" not in h:
                p.error("--header-env needs Header-Name=ENV_VAR")
            a.headers.append(tuple(h.split("=", 1)))
    if not 1 <= a.attempts <= 20 or not 1 <= a.concurrency <= 32:
        p.error("attempts must be 1-20 and concurrency 1-32")
    a.model_config = json.load(open(a.model_config, encoding="utf-8")) if a.model_config else {}

    cases = []
    with open(a.dataset, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                c = json.loads(line)
                if "question_id" in c and "question" in c:
                    cases.append(c)
    if a.limit:
        cases = cases[: a.limit]

    done = set()
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    if a.resume and os.path.exists(a.out):
        with open(a.out, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    done.add((r["question_id"], r["attempt"]))
                except (ValueError, KeyError):
                    pass
    elif os.path.exists(a.out):
        p.error(f"{a.out} exists; use --resume or a new run id (results are never overwritten)")

    jobs = [(c, n) for c in cases for n in range(1, a.attempts + 1) if (c["question_id"], n) not in done]
    lock = threading.Lock()
    counts = {"written": 0, "errors": 0}
    with open(a.out, "a", encoding="utf-8") as out, ThreadPoolExecutor(max_workers=a.concurrency) as pool:
        for row in pool.map(lambda j: run_attempt(a, *j), jobs):
            with lock:
                out.write(json.dumps(row) + "\n")
                out.flush()
                counts["written"] += 1
                counts["errors"] += 1 if row["error"] else 0
    print(json.dumps({"cases": len(cases), "attempts_per_case": a.attempts, "skipped_already_done": len(done),
                      **counts, "out": a.out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
