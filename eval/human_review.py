#!/usr/bin/env python3
"""Human memo review: design validation and inter-rater agreement.

The review is over *memos*, not over case gold.  Three reviewers each rate ten
memos on five binary items; each pair of reviewers shares two memos, which gives
3 x 2 x 5 = 30 paired binary judgements for Cohen's kappa.

Usage::

    python3 eval/human_review.py --reported          # author-reported kappa
    python3 eval/human_review.py --ratings ratings.csv  # recompute from sheets

The distinction matters: ``author_reported`` is a number supplied by the project
author without the raw sheets in the repository; ``verified`` means the script
recomputed it from row-level 0/1 ratings.
"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/eval/human_review"
DEFAULT_OUT = ROOT / "runs/bench_v2/human_review/summary.json"

ITEMS = ["traceable_conclusion", "facts_vs_assumptions", "gap_honesty",
         "version_and_limitation", "readability"]


def load_ratings(path: Path) -> dict[str, dict[str, dict[str, int]]]:
    data: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(dict))
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            reviewer = (row.get("reviewer") or "").strip()
            case = (row.get("case_id") or "").strip()
            item = (row.get("item_id") or "").strip()
            raw = (row.get("score") or "").strip()
            if not reviewer or not case or not item:
                raise ValueError(f"incomplete row: {row}")
            if raw not in ("0", "1"):
                raise ValueError(f"score must be 0/1, got {raw!r} for {reviewer}/{case}/{item}")
            if item in data[reviewer][case]:
                raise ValueError(f"duplicate rating {reviewer}/{case}/{item}")
            data[reviewer][case][item] = int(raw)
    return data


def cohen_kappa(pairs: list[tuple[int, int]]) -> dict:
    n = len(pairs)
    if n == 0:
        return {"n": 0, "percent_agreement": None, "kappa": None}
    observed = sum(a == b for a, b in pairs) / n
    a_counts, b_counts = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum((a_counts[k] / n) * (b_counts[k] / n) for k in (0, 1))
    if expected >= 1.0:
        kappa = 1.0 if observed >= 1.0 else 0.0
    else:
        kappa = (observed - expected) / (1 - expected)
    return {"n": n, "percent_agreement": round(observed, 4), "kappa": round(kappa, 4)}


def kappa_ci(pairs: list[tuple[int, int]], seed: int = 20261127,
             bootstrap: int = 2000) -> dict:
    """Item-level bootstrap; indicative only (30 paired judgements)."""
    if not pairs:
        return {"lo": None, "hi": None}
    rng = random.Random(seed)
    values = []
    for _ in range(bootstrap):
        sample = [pairs[rng.randrange(len(pairs))] for _ in range(len(pairs))]
        k = cohen_kappa(sample)["kappa"]
        if k is not None:
            values.append(k)
    values.sort()
    return {"lo": values[int(0.025 * (len(values) - 1))],
            "hi": values[int(0.975 * (len(values) - 1))]}


def design_report(data: dict[str, dict[str, dict[str, int]]],
                  expect_reviewers: int = 3, expect_cases: int = 10,
                  expect_items: int = 5, expect_overlap: int = 2) -> dict:
    reviewers = sorted(data)
    issues, warnings = [], []
    if len(reviewers) != expect_reviewers:
        issues.append(f"expected {expect_reviewers} reviewers, got {len(reviewers)}")
    per_reviewer = {r: len(data[r]) for r in reviewers}
    for r, n in per_reviewer.items():
        if n != expect_cases:
            issues.append(f"{r} rated {n} cases, expected {expect_cases}")
    for r in reviewers:
        for case, items in data[r].items():
            missing = [item for item in ITEMS if item not in items]
            if len(items) != expect_items or missing:
                issues.append(f"{r}/{case} has {len(items)} items, missing={missing}")
    overlaps = {}
    for a, b in itertools.combinations(reviewers, 2):
        common = set(data[a]) & set(data[b])
        overlaps[f"{a}-{b}"] = len(common)
        if len(common) < expect_overlap:
            issues.append(f"{a}-{b} overlap {len(common)} < {expect_overlap}")
        elif len(common) > expect_overlap:
            warnings.append(f"{a}-{b} overlap {len(common)} > {expect_overlap}")
    return {"reviewers": reviewers, "cases_per_reviewer": per_reviewer,
            "pair_overlaps": overlaps, "issues": issues, "warnings": warnings,
            "design_ok": not issues}


def compute(data: dict[str, dict[str, dict[str, int]]]) -> dict:
    design = design_report(data)
    reviewers = design["reviewers"]
    pairs_out, all_pairs = [], []
    for a, b in itertools.combinations(reviewers, 2):
        common_cases = sorted(set(data[a]) & set(data[b]))
        pairs = []
        for case in common_cases:
            shared_items = [item for item in ITEMS
                            if item in data[a][case] and item in data[b][case]]
            pairs.extend((data[a][case][item], data[b][case][item])
                         for item in shared_items)
        stats = cohen_kappa(pairs)
        stats.update({"a": a, "b": b, "cases": common_cases,
                      "ci": kappa_ci(pairs)})
        pairs_out.append(stats)
        all_pairs.extend(pairs)

    pooled = cohen_kappa(all_pairs)
    pooled["ci"] = kappa_ci(all_pairs)
    item_pass = {}
    for item in ITEMS:
        values = [score for r in reviewers for case in data[r]
                  for iid, score in data[r][case].items() if iid == item]
        item_pass[item] = {"n": len(values),
                           "pass_rate": round(statistics.mean(values), 4) if values else None}
    per_reviewer = {}
    for r in reviewers:
        values = [score for case in data[r] for score in data[r][case].values()]
        per_reviewer[r] = {"n_cases": len(data[r]), "n_items": len(values),
                           "pass_rate": round(statistics.mean(values), 4) if values else None}
    kappas = [p["kappa"] for p in pairs_out if p["kappa"] is not None]
    return {
        "status": "verified",
        "computed": True,
        "design": design,
        "pairs": pairs_out,
        "pooled": pooled,
        "mean_pairwise_kappa": round(statistics.mean(kappas), 4) if kappas else None,
        "per_item": item_pass,
        "per_reviewer": per_reviewer,
        "raw_sheets_imported": True,
        "note": ("Cohen's kappa on binary memo-review items. It measures reviewer "
                 "agreement, not legal correctness."),
    }


def reported_summary(path: Path = DATA / "reported.json") -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload.update({
        "status": "author_reported",
        "computed": False,
        "raw_sheets_imported": False,
        "source": str(path.relative_to(ROOT)),
    })
    payload.setdefault("note", "author-reported; raw rating sheets are not in the repository")
    return payload


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--ratings", type=Path,
                       help="long CSV: reviewer,case_id,item_id,score")
    group.add_argument("--reported", action="store_true",
                       help="emit the author-reported summary without raw sheets")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    if args.reported:
        summary = reported_summary()
    else:
        summary = compute(load_ratings(args.ratings))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    verdict = summary.get("pooled", {}).get("kappa", summary.get("kappa"))
    print(json.dumps({"status": summary["status"], "kappa": verdict,
                      "design_ok": summary.get("design", {}).get("design_ok"),
                      "out": str(args.out)}, ensure_ascii=False))
    if not summary.get("design", {}).get("design_ok", True):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
