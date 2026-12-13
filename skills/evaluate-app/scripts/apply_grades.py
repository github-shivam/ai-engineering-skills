#!/usr/bin/env python3
"""Turn metric grades into the case-level `passed` field that summarize.py aggregates.

    python apply_grades.py --results results.jsonl --out graded.jsonl \
        --labels judge-correctness.jsonl:correct --labels judge-faithfulness.jsonl:supported \
        [--dataset tuning.jsonl --match exact|numeric] [--abstention judge-abstention.jsonl]

For each result line (question_id, attempt):
- every --labels file is a judge output; the part after ':' lists the passing labels (comma-separated);
- --match exact/numeric compares the response with the dataset's expected_answer (numeric uses
  numeric_tolerance from the case, default 0);
- unanswerable cases (answerable=false) pass only if --abstention says "abstained".
passed = true if every grade passes, false if any grade fails, null if any grade is missing
(an app error counts as a failure). Per-metric results are stored under `scores`.
The input file is never modified. Exit 0, or 2 on bad input.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _jsonl import read_jsonl  # noqa: E402

NUM = re.compile(r"-?\d+(?:[.,]\d+)?")


def norm(text):
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def key(row):
    return (str(row.get("question_id")), int(row.get("attempt") or 1))


def load_labels(spec):
    if ":" not in spec:
        raise ValueError(f"--labels needs FILE:passing_label[,label], got {spec!r}")
    path, passing = spec.rsplit(":", 1)
    rows, errors = read_jsonl(path)
    if errors:
        raise ValueError(f"{path}: {errors[0]}")
    metric = next((r.get("metric") for r in rows if r.get("metric")), Path(path).stem)
    return metric, {key(r): r.get("label") for r in rows}, {x.strip() for x in passing.split(",") if x.strip()}


def match(kind, response, case):
    expected = case.get("expected_answer")
    if response is None or expected in (None, ""):
        return None
    if kind == "exact":
        return norm(response) == norm(expected)
    nums = NUM.findall(str(response))
    try:
        target = float(str(expected).replace(",", "."))
    except ValueError:
        return None
    tol = float(case.get("numeric_tolerance") or 0)
    return any(abs(float(n.replace(",", ".")) - target) <= tol for n in nums)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--results", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--labels", action="append", default=[])
    p.add_argument("--dataset", nargs="+", type=Path, default=[])
    p.add_argument("--match", choices=["none", "exact", "numeric"], default="none")
    p.add_argument("--abstention", help="judge file for the abstention metric")
    a = p.parse_args(argv)
    if a.out.exists() or a.out.resolve() == a.results.resolve():
        p.error("--out must be a new file")
    try:
        metrics = [load_labels(s) for s in a.labels]
        abst = load_labels(a.abstention + ":abstained") if a.abstention else None
    except (ValueError, OSError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    cases = {}
    for f in a.dataset:
        rows, _ = read_jsonl(f)
        cases.update({str(c.get("question_id")): c for c in rows})
    if (a.match != "none" or abst) and not cases:
        p.error("--match and --abstention need --dataset")

    results, errors = read_jsonl(a.results)
    if errors:
        print(json.dumps({"error": f"results: {errors[0]}"}))
        return 2
    summary = {"rows": 0, "passed": 0, "failed": 0, "ungraded": 0}
    with open(a.out, "w", encoding="utf-8") as out:
        for r in results:
            r.pop("_line", None)
            k = key(r)
            case = cases.get(k[0], {})
            verdicts = {}
            unanswerable = case.get("answerable") is False
            if r.get("error"):
                verdicts["app_error"] = False
            elif unanswerable and abst:
                lbl = abst[1].get(k)
                verdicts["abstention"] = None if lbl is None else lbl in abst[2]
            else:
                for metric, labels, passing in metrics:
                    lbl = labels.get(k)
                    verdicts[metric] = None if lbl is None else lbl in passing
                if a.match != "none" and not unanswerable:
                    verdicts[f"{a.match}_match"] = match(a.match, r.get("response"), case)
            scores = dict(r.get("scores") or {})
            scores.update(verdicts)
            r["scores"] = scores
            vals = list(verdicts.values())
            if not vals or any(v is None for v in vals) and False not in vals:
                r["passed"] = None
            else:
                r["passed"] = False if False in vals else True
            summary["rows"] += 1
            summary["passed" if r["passed"] is True else "failed" if r["passed"] is False else "ungraded"] += 1
            out.write(json.dumps(r) + "\n")
    print(json.dumps({**summary, "out": str(a.out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
