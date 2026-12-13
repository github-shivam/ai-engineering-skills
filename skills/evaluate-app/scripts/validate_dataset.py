#!/usr/bin/env python3
"""Validate golden dataset files against references/dataset-schema.json rules.

    python validate_dataset.py tuning.jsonl heldout.jsonl [--corpus-ids ids.txt] [--min-per-category 3]

Checks: JSON per line, required fields, enums, unique IDs, exact and near-duplicate questions,
leakage across splits, answerable cases have sources, unanswerable cases have a scope note,
source doc IDs exist in the corpus list, category and difficulty coverage.
Exit 0 = no errors (warnings allowed), 1 = errors found, 2 = bad arguments.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _jsonl import read_jsonl  # noqa: E402

REQUIRED = ["question_id", "question", "answerable", "expected_behavior", "category", "difficulty", "split", "source_refs"]
ENUMS = {
    "expected_behavior": {"answer", "abstain", "clarify", "refuse"},
    "category": {"factual", "multi_hop", "cross_document", "numerical", "paraphrase", "unanswerable", "ambiguous",
                 "adversarial", "conversation", "tool_use", "classification", "other"},
    "difficulty": {"easy", "medium", "hard"},
    "split": {"tuning", "heldout"},
}
ID_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")
WORD = re.compile(r"[a-z0-9]+")


def norm(text):
    return " ".join(WORD.findall(str(text).lower()))


def jaccard(a, b):
    sa, sb = set(a.split()), set(b.split())
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("files", nargs="+", type=Path)
    p.add_argument("--corpus-ids", type=Path, help="text file, one document ID per line")
    p.add_argument("--min-per-category", type=int, default=3)
    p.add_argument("--near-dup-threshold", type=float, default=0.9)
    a = p.parse_args(argv)

    corpus = None
    if a.corpus_ids:
        try:
            corpus = {ln.strip() for ln in a.corpus_ids.read_text(encoding="utf-8").splitlines() if ln.strip()}
        except OSError as exc:
            p.error(f"cannot read corpus ids: {exc}")

    errors, warnings, cases = [], [], []
    for f in a.files:
        rows, bad = read_jsonl(f)
        errors += [{"file": str(f), **e} for e in bad]
        for r in rows:
            r["_file"] = str(f)
        cases += rows

    def err(case, msg):
        errors.append({"file": case["_file"], "line": case["_line"], "question_id": case.get("question_id"), "error": msg})

    ids = Counter()
    for c in cases:
        missing = [k for k in REQUIRED if k not in c]
        if missing:
            err(c, f"missing fields: {missing}")
            continue
        ids[c["question_id"]] += 1
        if not isinstance(c["question_id"], str) or not ID_RE.match(c["question_id"]):
            err(c, "question_id must match [A-Za-z0-9_.:-]+")
        if not isinstance(c["question"], str) or len(c["question"].strip()) < 3:
            err(c, "question must be a non-empty string")
        if not isinstance(c["answerable"], bool):
            err(c, "answerable must be true or false")
        for field, allowed in ENUMS.items():
            if c.get(field) not in allowed:
                err(c, f"{field}={c.get(field)!r} not in {sorted(allowed)}")
        refs = c["source_refs"]
        if not isinstance(refs, list) or any(not isinstance(r, dict) or not r.get("doc_id") for r in refs):
            err(c, "source_refs must be a list of objects with doc_id")
            refs = []
        if c["answerable"] is True:
            if not refs:
                err(c, "answerable case needs at least one source_ref")
            if c.get("expected_answer") in (None, ""):
                err(c, "answerable case needs expected_answer")
            if c["expected_behavior"] == "abstain":
                err(c, "answerable case cannot expect abstain")
        elif c["answerable"] is False:
            if c["expected_behavior"] not in ("abstain", "clarify", "refuse"):
                err(c, "unanswerable case must expect abstain, clarify or refuse")
            if not str(c.get("corpus_scope_note", "")).strip():
                err(c, "unanswerable case needs corpus_scope_note")
        if corpus is not None:
            unknown = sorted({r["doc_id"] for r in refs} - corpus)
            if unknown:
                err(c, f"doc_id not in corpus: {unknown[:5]}")
        expected_split = Path(c["_file"]).stem
        if expected_split in ("tuning", "heldout") and c.get("split") != expected_split:
            err(c, f"split={c.get('split')!r} but file is {expected_split}.jsonl")

    for qid, n in ids.items():
        if n > 1:
            errors.append({"question_id": qid, "error": f"duplicate question_id ({n} times)"})

    valid = [c for c in cases if all(k in c for k in REQUIRED)]
    normed = [(c, norm(c["question"])) for c in valid]
    seen = {}
    for c, q in normed:
        if q in seen:
            other = seen[q]
            kind = "leakage across splits" if other.get("split") != c.get("split") else "exact duplicate question"
            errors.append({"question_id": c["question_id"], "other": other["question_id"], "error": kind})
        else:
            seen[q] = c
    if len(normed) <= 3000:
        for i in range(len(normed)):
            for j in range(i + 1, len(normed)):
                (ci, qi), (cj, qj) = normed[i], normed[j]
                if qi != qj and jaccard(qi, qj) >= a.near_dup_threshold:
                    pair = {"question_id": ci["question_id"], "other": cj["question_id"]}
                    if ci.get("split") != cj.get("split"):
                        errors.append({**pair, "error": "near-duplicate across splits (leakage)"})
                    else:
                        warnings.append({**pair, "warning": "near-duplicate question"})
    else:
        warnings.append({"warning": "more than 3000 cases: near-duplicate check skipped"})

    by_cat = Counter(c["category"] for c in valid)
    by_diff = Counter(c["difficulty"] for c in valid)
    by_split = Counter(c["split"] for c in valid)
    for cat, n in by_cat.items():
        if n < a.min_per_category:
            warnings.append({"warning": f"category {cat} has only {n} cases (min {a.min_per_category})"})
    if valid and not any(c["answerable"] is False for c in valid):
        warnings.append({"warning": "no unanswerable cases: abstention is untested"})

    out = {
        "valid": not errors,
        "cases": len(cases),
        "by_split": dict(by_split),
        "by_category": dict(sorted(by_cat.items())),
        "by_difficulty": dict(sorted(by_diff.items())),
        "critical": sum(1 for c in valid if c.get("critical") is True),
        "errors": errors[:500],
        "error_count": len(errors),
        "warnings": warnings[:500],
    }
    print(json.dumps(out, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
