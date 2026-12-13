#!/usr/bin/env python3
"""Aggregate evaluation results with uncertainty, thresholds and baseline comparison.

    python summarize.py results.jsonl [--thresholds thresholds.json] [--baseline baseline.json|results.jsonl]
                        [--attempt-policy all|majority|any] [--variant NAME] [--bootstrap 2000] [--seed 0]
                        [--out summary.json]

Input rows follow references/results-schema.json. Rows with schema problems are reported with
line numbers and excluded; any schema problem makes the metrics verdict INCOMPLETE.
An attempt with an error and no grade counts as failed. passed=null counts as ungraded.
This script is not an LLM metric evaluator: it aggregates grades that already exist.
Exit 0 = summary produced, 2 = input unreadable.
"""
import argparse
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _jsonl import read_jsonl  # noqa: E402

KNOWN_THRESHOLDS = {"pass_rate_min", "pass_rate_ci_lower_min", "error_rate_max", "ungraded_rate_max",
                    "p95_latency_ms_max", "max_new_failures_vs_baseline"}


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def check_row(r):
    problems = []
    if not isinstance(r.get("question_id"), str) or not r.get("question_id"):
        problems.append("question_id must be a non-empty string")
    att = r.get("attempt", 1)
    if not isinstance(att, int) or isinstance(att, bool) or att < 1:
        problems.append("attempt must be an integer >= 1")
    if "passed" not in r:
        problems.append("passed is required (true, false or null)")
    elif r["passed"] is not None and not isinstance(r["passed"], bool):
        problems.append(f"passed must be true, false or null, got {type(r['passed']).__name__}")
    lat = r.get("latency_ms")
    if lat is not None and not (is_num(lat) and lat >= 0):
        problems.append("latency_ms must be a non-negative number or null")
    if r.get("error") is not None and not isinstance(r.get("error"), str):
        problems.append("error must be a string or null")
    return problems


def attempt_outcome(r):
    if r.get("passed") is True:
        return "pass"
    if r.get("passed") is False or r.get("error"):
        return "fail"
    return "ungraded"


def case_outcome(outcomes, policy):
    graded = [o for o in outcomes if o != "ungraded"]
    if not graded:
        return "ungraded"
    if policy == "all":
        if "fail" in graded:
            return "fail"
        return "pass" if len(graded) == len(outcomes) else "ungraded"
    if policy == "any":
        return "pass" if "pass" in graded else "fail"
    passes = graded.count("pass")
    if passes * 2 > len(outcomes):
        return "pass"
    if (len(graded) - passes) * 2 >= len(outcomes):
        return "fail"
    return "ungraded"


def percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    idx = max(0, math.ceil(q / 100 * len(sorted_vals)) - 1)
    return sorted_vals[idx]


def bootstrap_ci(values, n_boot, rng):
    """95% percentile bootstrap of the mean of 0/1 values."""
    n = len(values)
    if n == 0:
        return None
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return [round(means[int(0.025 * n_boot)], 4), round(means[min(n_boot - 1, int(0.975 * n_boot))], 4)]


def load_case_outcomes(path, policy, variant):
    """Baseline may be a summary.json from this script or a raw results.jsonl."""
    if path.suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        return data.get("case_outcomes", {}), data.get("run_id")
    rows, _ = read_jsonl(path)
    grouped = defaultdict(list)
    for r in rows:
        if not check_row(r) and (variant is None or r.get("variant") == variant):
            grouped[r["question_id"]].append(attempt_outcome(r))
    return {q: case_outcome(o, policy) for q, o in grouped.items()}, None


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("results", type=Path)
    p.add_argument("--thresholds", type=Path)
    p.add_argument("--baseline", type=Path)
    p.add_argument("--attempt-policy", choices=["all", "majority", "any"], default="all")
    p.add_argument("--variant")
    p.add_argument("--bootstrap", type=int, default=2000)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    rng = random.Random(a.seed)

    rows, parse_errors = read_jsonl(a.results)
    if parse_errors and parse_errors[0]["line"] == 0:
        print(json.dumps({"error": parse_errors[0]["error"]}))
        return 2

    schema_errors = list(parse_errors)
    good = []
    for r in rows:
        problems = check_row(r)
        if problems:
            schema_errors.append({"line": r["_line"], "error": "; ".join(problems)})
        else:
            good.append(r)

    variants = sorted({r.get("variant") for r in good if r.get("variant") is not None})
    if a.variant is not None:
        good = [r for r in good if r.get("variant") == a.variant]
    elif len(variants) > 1:
        print(json.dumps({"error": f"results contain several variants {variants}; pass --variant"}))
        return 2

    grouped = defaultdict(list)
    for r in good:
        grouped[r["question_id"]].append(r)
    outcomes = {q: case_outcome([attempt_outcome(r) for r in rs], a.attempt_policy) for q, rs in grouped.items()}

    n_cases = len(outcomes)
    passed = sum(1 for o in outcomes.values() if o == "pass")
    failed = sum(1 for o in outcomes.values() if o == "fail")
    ungraded = n_cases - passed - failed
    graded_vals = [1 if o == "pass" else 0 for o in outcomes.values() if o != "ungraded"]
    pass_rate = passed / len(graded_vals) if graded_vals else None
    ci = bootstrap_ci(graded_vals, a.bootstrap, rng) if graded_vals else None

    attempts = len(good)
    errors = sum(1 for r in good if r.get("error"))
    lat = sorted(r["latency_ms"] for r in good if is_num(r.get("latency_ms")))
    latency = {"samples": len(lat)}
    for q, min_n in ((50, 1), (95, 20), (99, 100)):
        latency[f"p{q}_ms"] = percentile(lat, q)
        latency[f"p{q}_low_sample"] = len(lat) < min_n
    costs = [r["cost_usd"] for r in good if is_num(r.get("cost_usd"))]

    summary = {
        "results_file": str(a.results),
        "run_id": next((r.get("run_id") for r in good if r.get("run_id")), None),
        "variant": a.variant,
        "attempt_policy": a.attempt_policy,
        "cases": n_cases,
        "attempts": attempts,
        "passed": passed,
        "failed": failed,
        "ungraded": ungraded,
        "pass_rate_graded": round(pass_rate, 4) if pass_rate is not None else None,
        "pass_rate_ci95": ci,
        "ungraded_rate": round(ungraded / n_cases, 4) if n_cases else None,
        "error_rate_attempts": round(errors / attempts, 4) if attempts else None,
        "latency": latency,
        "cost_usd_total": round(sum(costs), 6) if costs else None,
        "cost_attempts_with_data": len(costs),
        "schema_errors": schema_errors[:200],
        "schema_error_count": len(schema_errors),
        "case_outcomes": dict(sorted(outcomes.items())),
    }

    if a.baseline:
        try:
            base, base_id = load_case_outcomes(a.baseline, a.attempt_policy, a.variant)
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": f"cannot read baseline: {exc}"}))
            return 2
        common = sorted(q for q in outcomes if q in base and outcomes[q] != "ungraded" and base[q] != "ungraded")
        new_fail = [q for q in common if base[q] == "pass" and outcomes[q] == "fail"]
        new_pass = [q for q in common if base[q] == "fail" and outcomes[q] == "pass"]
        diffs = [(1 if outcomes[q] == "pass" else 0) - (1 if base[q] == "pass" else 0) for q in common]
        delta_ci = None
        if diffs:
            n = len(diffs)
            boots = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(a.bootstrap))
            delta_ci = [round(boots[int(0.025 * a.bootstrap)], 4), round(boots[min(a.bootstrap - 1, int(0.975 * a.bootstrap))], 4)]
        summary["baseline"] = {
            "file": str(a.baseline),
            "run_id": base_id,
            "paired_cases": len(common),
            "new_failures": new_fail[:200],
            "new_failure_count": len(new_fail),
            "new_passes": new_pass[:200],
            "new_pass_count": len(new_pass),
            "pass_rate_delta": round(sum(diffs) / len(diffs), 4) if diffs else None,
            "pass_rate_delta_ci95": delta_ci,
            "cases_only_in_current": len(set(outcomes) - set(base)),
            "cases_only_in_baseline": len(set(base) - set(outcomes)),
        }

    checks, unknown = [], []
    if a.thresholds:
        try:
            th = json.loads(a.thresholds.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(json.dumps({"error": f"cannot read thresholds: {exc}"}))
            return 2
        unknown = sorted(k for k in th if k not in KNOWN_THRESHOLDS and th[k] is not None)

        def add(name, value, limit, ok_fn, why_none="no data"):
            if limit is None:
                return
            if value is None:
                checks.append({"threshold": name, "limit": limit, "value": None, "status": "not_evaluable", "reason": why_none})
            else:
                checks.append({"threshold": name, "limit": limit, "value": value, "status": "pass" if ok_fn(value, limit) else "fail"})

        add("pass_rate_min", summary["pass_rate_graded"], th.get("pass_rate_min"), lambda v, l: v >= l)
        add("pass_rate_ci_lower_min", ci[0] if ci else None, th.get("pass_rate_ci_lower_min"), lambda v, l: v >= l)
        add("error_rate_max", summary["error_rate_attempts"], th.get("error_rate_max"), lambda v, l: v <= l)
        add("ungraded_rate_max", summary["ungraded_rate"], th.get("ungraded_rate_max"), lambda v, l: v <= l)
        p95 = None if latency["p95_low_sample"] else latency["p95_ms"]
        add("p95_latency_ms_max", p95, th.get("p95_latency_ms_max"), lambda v, l: v <= l, "fewer than 20 latency samples")
        nf = summary.get("baseline", {}).get("new_failure_count")
        add("max_new_failures_vs_baseline", nf, th.get("max_new_failures_vs_baseline"), lambda v, l: v <= l, "no --baseline given")

    if not a.thresholds or not checks:
        verdict, reason = "INCOMPLETE", "no thresholds supplied"
    elif schema_errors:
        verdict, reason = "INCOMPLETE", "schema errors in results"
    elif any(c["status"] == "fail" for c in checks):
        verdict, reason = "FAIL", "threshold missed"
    elif any(c["status"] == "not_evaluable" for c in checks):
        verdict, reason = "INCOMPLETE", "a threshold could not be evaluated"
    else:
        verdict, reason = "PASS", "all supplied thresholds met"
    summary["threshold_checks"] = checks
    summary["thresholds_for_agent"] = unknown
    summary["metrics_verdict"] = verdict
    summary["metrics_verdict_reason"] = reason
    summary["note"] = ("metrics_verdict covers these aggregates only. The skill's final verdict also requires a reviewed "
                       "dataset, calibrated judges, and any thresholds listed in thresholds_for_agent.")

    text = json.dumps(summary, indent=2)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
