#!/usr/bin/env python3
"""Judge calibration and panel aggregation. Standard library only.

Cohen's kappa between two label files (e.g. judge vs human):
    python agreement.py kappa --a judge.jsonl --b human.jsonl [--min-kappa 0.6]

Majority vote across a panel of judges:
    python agreement.py panel judge_a.jsonl judge_b.jsonl judge_c.jsonl [--out panel.jsonl]

Label files: one {"question_id": "...", "label": "..."} per line (judge.py output works directly).
Rows with "attempt" > 1 are keyed "<question_id>#<attempt>"; human labels without an attempt match attempt 1.
Rows whose label is null (ungraded) are skipped and counted.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _jsonl import read_jsonl  # noqa: E402


def load_labels(path):
    rows, errors = read_jsonl(path)
    labels = {}
    for r in rows:
        qid, label = r.get("question_id"), r.get("label")
        if qid is None:
            errors.append({"line": r["_line"], "error": "missing question_id"})
            continue
        if label is None:
            errors.append({"line": r["_line"], "error": "ungraded (label null), skipped"})
            continue
        attempt = r.get("attempt") or 1
        labels[str(qid) if attempt == 1 else f"{qid}#{attempt}"] = str(label)
    return labels, errors


def cohen_kappa(pairs):
    n = len(pairs)
    if n == 0:
        return None, None
    observed = sum(1 for x, y in pairs if x == y) / n
    ca, cb = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    expected = sum(ca[k] * cb.get(k, 0) for k in ca) / (n * n)
    if expected == 1.0:
        return (1.0 if observed == 1.0 else 0.0), observed
    return (observed - expected) / (1 - expected), observed


def cmd_kappa(a):
    la, ea = load_labels(a.a)
    lb, eb = load_labels(a.b)
    common = sorted(set(la) & set(lb))
    pairs = [(la[q], lb[q]) for q in common]
    kappa, agree = cohen_kappa(pairs)
    confusion = Counter(f"{x} -> {y}" for x, y in pairs)
    out = {
        "n": len(pairs),
        "only_in_a": len(set(la) - set(lb)),
        "only_in_b": len(set(lb) - set(la)),
        "percent_agreement": round(agree, 4) if agree is not None else None,
        "cohen_kappa": round(kappa, 4) if kappa is not None else None,
        "min_kappa": a.min_kappa,
        "min_n": a.min_n,
        "calibrated": bool(kappa is not None and kappa >= a.min_kappa and len(pairs) >= a.min_n),
        "confusion": dict(sorted(confusion.items())),
        "disagreements": [q for q in common if la[q] != lb[q]][:200],
        "input_errors": (ea + eb)[:100],
    }
    print(json.dumps(out, indent=2))
    return 0


def cmd_panel(a):
    judges, errors = [], []
    for f in a.files:
        labels, e = load_labels(f)
        judges.append(labels)
        errors += [{"file": str(f), **x} for x in e]
    qids = sorted(set().union(*judges)) if judges else []
    rows, no_majority, dissent = [], [], []
    for q in qids:
        votes = [j[q] for j in judges if q in j]
        counts = Counter(votes)
        top, top_n = counts.most_common(1)[0]
        majority = top if top_n > len(judges) / 2 else None
        if majority is None:
            no_majority.append(q)
        elif len(counts) > 1 or len(votes) < len(judges):
            dissent.append(q)
        rows.append({"question_id": q, "label": majority, "votes": dict(counts), "n_judges": len(votes)})
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
    print(json.dumps({
        "judges": len(judges),
        "cases": len(rows),
        "unanimous": len(rows) - len(no_majority) - len(dissent),
        "majority_with_dissent": len(dissent),
        "no_majority": len(no_majority),
        "send_to_human_review": (no_majority + dissent)[:500],
        "input_errors": errors[:100],
    }, indent=2))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("kappa")
    k.add_argument("--a", type=Path, required=True)
    k.add_argument("--b", type=Path, required=True)
    k.add_argument("--min-kappa", type=float, default=0.6)
    k.add_argument("--min-n", type=int, default=50)
    pn = sub.add_parser("panel")
    pn.add_argument("files", nargs="+", type=Path)
    pn.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    return cmd_kappa(a) if a.cmd == "kappa" else cmd_panel(a)


if __name__ == "__main__":
    sys.exit(main())
