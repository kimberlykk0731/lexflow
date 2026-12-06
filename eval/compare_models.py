#!/usr/bin/env python3
"""Paired model attribution: raw ``--llm api`` vs ``--llm mock`` on the same cases.

The difference covers the whole LLM pipeline (extraction, routing disambiguation,
question rewriting, plain-language note), not extraction alone.  That caveat is
printed in the report.  If the API run does not exist, this script writes a TBD
file instead of fabricating numbers.

    python3 eval/compare_models.py --api runs/bench_v2/final_api \
        --mock runs/bench_v2/final_mock --condition full
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
from metrics_v2 import ci

KEYS = ["correct_coverage", "formula_agreement", "questions",
        "verification_defect_count", "elapsed_ms"]


def load_rows(path: Path, condition: str) -> dict:
    results = path / "results.jsonl"
    if not results.exists():
        return {}
    rows = {}
    for line in results.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["condition"] != condition:
            continue
        rows.setdefault(row["case_id"], []).append(row)
    return rows


def per_case(rows: dict, key: str) -> dict:
    out = {}
    for case_id, case_rows in rows.items():
        values = []
        for row in case_rows:
            value = row.get(key) if key == "elapsed_ms" else (row.get("scores") or {}).get(key)
            if value is not None and not isinstance(value, dict):
                values.append(float(value))
        if values:
            out[case_id] = statistics.mean(values)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--api", type=Path)
    ap.add_argument("--mock", type=Path)
    ap.add_argument("--condition", default="full")
    ap.add_argument("--out", type=Path, default=ROOT / "runs/bench_v2/model_attribution.json")
    args = ap.parse_args()
    if not args.api or not (args.api / "results.jsonl").exists():
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({
            "status": "TBD",
            "reason": "no api run; set LLM_API_KEY and run make eval-api",
            "condition": args.condition, "paired": {},
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "TBD", "out": str(args.out)}, ensure_ascii=False))
        return 0
    api = load_rows(args.api, args.condition)
    mock = load_rows(args.mock, args.condition) if args.mock else {}
    paired = {}
    for key in KEYS:
        a, m = per_case(api, key), per_case(mock, key)
        cases = sorted(a.keys() & m.keys()) if m else sorted(a)
        if not cases:
            continue
        deltas = [a[c] - m[c] for c in cases] if m else []
        entry = {"api": round(statistics.mean(a[c] for c in cases), 4),
                 "mock": round(statistics.mean(m[c] for c in cases), 4) if m else None,
                 "mean": None, "lo": None, "hi": None, "n_cases": len(cases)}
        if deltas:
            stats = ci(deltas)
            entry.update({"mean": round(statistics.mean(deltas), 4),
                          "lo": stats["lo"], "hi": stats["hi"]})
        paired[key] = entry
    payload = {"status": "ok" if mock else "api_only", "condition": args.condition,
               "caveat": "差值包含抽取/分诊/改写/解释等全部 LLM 站点，不能单独归因于抽取。",
               "paired": paired}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    print(json.dumps({"status": payload["status"], "out": str(args.out),
                      "keys": list(paired)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
