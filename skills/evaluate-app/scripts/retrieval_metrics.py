#!/usr/bin/env python3
"""Deterministic retrieval metrics: hit@k, recall@k, precision@k, MRR, nDCG@k (binary relevance).

    python retrieval_metrics.py --dataset heldout.jsonl --results results.jsonl [--k 1 3 5 10]
                                [--level doc|chunk] [--per-case out.jsonl]

Relevant items = the case's source_refs (doc_id, or chunk_id with --level chunk).
Unanswerable cases and attempts without a `retrieved` list are N/A and excluded from the means;
their counts are reported. Multiple attempts per case are averaged per case first, then across cases.
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _jsonl import read_jsonl  # noqa: E402


def metrics_for(ranked, relevant, ks):
    out = {}
    first_hit = next((i for i, item in enumerate(ranked, 1) if item in relevant), None)
    out["mrr"] = 1.0 / first_hit if first_hit else 0.0
    for k in ks:
        top = ranked[:k]
        hits = [1 if item in relevant else 0 for item in top]
        found = len(set(top) & relevant)
        out[f"hit@{k}"] = 1.0 if found else 0.0
        out[f"recall@{k}"] = found / len(relevant)
        out[f"precision@{k}"] = sum(hits) / k
        dcg = sum(h / math.log2(i + 2) for i, h in enumerate(hits))
        ideal = sum(1 / math.log2(i + 2) for i in range(min(len(relevant), k)))
        out[f"ndcg@{k}"] = dcg / ideal if ideal else 0.0
    return out


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", type=Path, nargs="+", required=True)
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--k", type=int, nargs="+", default=[1, 3, 5, 10])
    p.add_argument("--level", choices=["doc", "chunk"], default="doc")
    p.add_argument("--per-case", type=Path)
    a = p.parse_args(argv)
    key = "doc_id" if a.level == "doc" else "chunk_id"

    cases, errs = {}, []
    for f in a.dataset:
        rows, e = read_jsonl(f)
        errs += [{"file": str(f), **x} for x in e]
        for r in rows:
            if "question_id" in r:
                cases[r["question_id"]] = r
    results, e = read_jsonl(a.results)
    errs += [{"file": str(a.results), **x} for x in e]

    per_case = defaultdict(list)
    na = {"unanswerable": 0, "no_retrieved": 0, "no_relevant_ids": 0, "unknown_question_id": 0}
    for r in results:
        case = cases.get(r.get("question_id"))
        if case is None:
            na["unknown_question_id"] += 1
            continue
        if case.get("answerable") is False:
            na["unanswerable"] += 1
            continue
        relevant = {ref.get(key) for ref in case.get("source_refs") or [] if ref.get(key)}
        if not relevant:
            na["no_relevant_ids"] += 1
            continue
        retrieved = r.get("retrieved")
        if not isinstance(retrieved, list):
            na["no_retrieved"] += 1
            continue
        ranked_items = sorted((x for x in retrieved if isinstance(x, dict) and x.get(key)), key=lambda x: x.get("rank", 10**9))
        ranked, seen = [], set()
        for x in ranked_items:  # de-duplicate (several chunks of one doc count once at doc level)
            if x[key] not in seen:
                seen.add(x[key])
                ranked.append(x[key])
        per_case[r["question_id"]].append(metrics_for(ranked, relevant, a.k))

    case_means = {}
    for qid, attempts in per_case.items():
        case_means[qid] = {m: sum(at[m] for at in attempts) / len(attempts) for m in attempts[0]}

    agg = {}
    if case_means:
        names = next(iter(case_means.values())).keys()
        agg = {m: round(sum(c[m] for c in case_means.values()) / len(case_means), 4) for m in names}

    if a.per_case:
        with open(a.per_case, "w", encoding="utf-8") as fh:
            for qid, vals in sorted(case_means.items()):
                fh.write(json.dumps({"question_id": qid, **{k: round(v, 4) for k, v in vals.items()}}) + "\n")

    print(json.dumps({"level": a.level, "cases_scored": len(case_means), "not_applicable": na,
                      "metrics": agg, "input_errors": errs[:100]}, indent=2))
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
