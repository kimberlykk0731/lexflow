#!/usr/bin/env python3
"""Freeze a comparable behavioural snapshot of an eval run and diff two runs.

The simulator produces a large ``results.jsonl`` whose trajectories and timing
change for harmless reasons.  Refactors must preserve the *decision* surface:
status, chosen claims, question keys, fact coverage and the rule-layer numbers.

    python3 eval/snapshot.py build runs/bench_v2/_freeze/mock_before
    python3 eval/snapshot.py diff A.json B.json

Only differences listed in ``ALLOWED`` may appear after the H1/L1/L2 fixes;
anything else is a regression.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SNAPSHOT_VERSION = 1
# Fields that the deliberate H1 / L1 / L2 fixes are allowed to move.  L1 and L2
# change compensation / entitlement arithmetic; H1 can drop a coerced fact.
ALLOWED = {"facts", "compensation_amount", "entitled", "amount"}


def _load_trajectory(row: dict, results_dir: Path) -> list[dict]:
    rel = row.get("trajectory_file")
    if not rel:
        return []
    path = results_dir / rel
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _final_result(row: dict, records: list[dict]) -> dict:
    if records:
        return records[-1].get("result") or {}
    return row


def row_snapshot(row: dict, records: list[dict]) -> dict:
    result = _final_result(row, records)
    analysis = result.get("analysis") or {}
    metadata = analysis.get("metadata") or {}
    compensation = metadata.get("compensation") or {}
    limitation = metadata.get("limitation") or {}
    question_keys = sorted({
        q.get("key", "")
        for rec in records
        for q in (rec.get("result") or {}).get("questions") or []
        if q.get("key")
    })
    active = row.get("active_facts")
    if isinstance(active, dict):
        facts = sorted((str(k), v) for k, v in active.items())
    else:
        facts = sorted(
            (f.get("key", ""), f.get("value"))
            for f in (result.get("facts") or [])
            if isinstance(f, dict) and f.get("superseded_by") is None
        )
    verification = result.get("verification") or {}
    defects = verification.get("defects") or []
    return {
        "status": row.get("status") or result.get("status"),
        "claims": sorted((row.get("initial_route") or {}).get("claims")
                         or result.get("claims") or []),
        "questions": question_keys,
        "first_correct_coverage": (row.get("first_scores") or {}).get("correct_coverage"),
        "compensation_amount": compensation.get("amount"),
        "entitled": compensation.get("entitled") if "entitled" in compensation else None,
        "amount": compensation.get("amount"),
        "limitation_deadline": limitation.get("deadline"),
        "illegal": metadata.get("illegal"),
        "verification_defects": sorted({d.get("code", "") for d in defects
                                        if d.get("code")}),
        "revision_success": (row.get("scores") or {}).get("revision_success"),
        "facts": facts,
    }


def build(results_dir: Path) -> dict:
    path = results_dir / "results.jsonl"
    if not path.exists():
        raise SystemExit(f"missing {path}")
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        records = _load_trajectory(row, results_dir)
        key = f"{row['case_id']}|{row['condition']}|v{row.get('variant', 0)}"
        rows[key] = row_snapshot(row, records)
    payload = {"snapshot_version": SNAPSHOT_VERSION, "source": str(results_dir), "rows": rows}
    (results_dir / "snapshot.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload


def diff(before: dict, after: dict) -> list[dict]:
    out = []
    for key in sorted(set(before["rows"]) | set(after["rows"])):
        b, a = before["rows"].get(key), after["rows"].get(key)
        if b is None or a is None:
            out.append({"key": key, "field": "<row>", "before": b is not None,
                        "after": a is not None})
            continue
        for field in sorted(set(b) | set(a)):
            if b.get(field) != a.get(field):
                out.append({"key": key, "field": field,
                            "before": b.get(field), "after": a.get(field)})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("results_dir", type=Path)
    d = sub.add_parser("diff")
    d.add_argument("before", type=Path)
    d.add_argument("after", type=Path)
    d.add_argument("--json-out", type=Path)
    d.add_argument("--allow-regressions", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "build":
        payload = build(args.results_dir)
        print(json.dumps({"rows": len(payload["rows"]),
                          "out": str(args.results_dir / "snapshot.json")}, ensure_ascii=False))
        return 0
    before = json.loads(args.before.read_text(encoding="utf-8"))
    after = json.loads(args.after.read_text(encoding="utf-8"))
    changes = diff(before, after)
    if args.json_out:
        args.json_out.write_text(json.dumps(changes, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
    allowed = [c for c in changes if c["field"] in ALLOWED]
    unexpected = [c for c in changes if c not in allowed]
    for c in changes:
        print(f"{'ALLOWED' if c in allowed else 'REGRESSION'} {c['key']} {c['field']}: "
              f"{c['before']!r} -> {c['after']!r}")
    print(json.dumps({"changes": len(changes), "allowed": len(allowed),
                      "unexpected": len(unexpected)}, ensure_ascii=False))
    if unexpected and not args.allow_regressions:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
