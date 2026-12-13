"""Shared JSONL reader for evaluate-app scripts. Standard library only."""
import json


def read_jsonl(path):
    """Return (rows, errors). Each error is {'line': n, 'error': text}. Never raises on bad lines."""
    rows, errors = [], []
    try:
        handle = open(path, encoding="utf-8")
    except OSError as exc:
        return [], [{"line": 0, "error": f"cannot open {path}: {exc.strerror}"}]
    with handle:
        for n, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError as exc:
                errors.append({"line": n, "error": f"invalid JSON: {exc.msg}"})
                continue
            if not isinstance(obj, dict):
                errors.append({"line": n, "error": "line is not a JSON object"})
                continue
            obj["_line"] = n
            rows.append(obj)
    return rows, errors
