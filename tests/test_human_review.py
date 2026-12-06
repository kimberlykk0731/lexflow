"""Human memo review: kappa math, design validation, author-reported fallback."""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT / "src"))

from human_review import (ITEMS, cohen_kappa, compute, design_report, load_ratings,
                          reported_summary)


def write_ratings(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=["reviewer", "case_id", "item_id",
                                                    "score", "notes"])
        writer.writeheader()
        writer.writerows(rows)


def synthetic_rows(disagreements: int = 0) -> list[dict]:
    reviewers = {"R1": [f"C{i:02d}" for i in range(1, 11)],
                 "R2": ["C01", "C02"] + [f"C{i:02d}" for i in range(11, 19)],
                 "R3": ["C03", "C04", "C11", "C12"] + [f"C{i:02d}" for i in range(19, 25)]}
    rows = []
    for r, cases in reviewers.items():
        for c in cases:
            for item in ITEMS:
                score = 1
                if disagreements and c.startswith("C0") and item == ITEMS[0] \
                        and r == "R2":
                    score = 0
                rows.append({"reviewer": r, "case_id": c, "item_id": item,
                             "score": str(score), "notes": ""})
    return rows


class TestKappa(unittest.TestCase):
    def test_perfect_agreement_with_variance_is_one(self):
        pairs = [(1, 1)] * 25 + [(0, 0)] * 25
        self.assertEqual(cohen_kappa(pairs)["kappa"], 1.0)

    def test_independent_raters_are_near_zero(self):
        pairs = [(1, 1)] * 25 + [(0, 0)] * 25 + [(1, 0)] * 25 + [(0, 1)] * 25
        self.assertEqual(cohen_kappa(pairs)["kappa"], 0.0)

    def test_known_table(self):
        # 50 items: A says yes 20, B says yes 10, agreement 40/50 = 0.80.
        pairs = [(1, 1)] * 10 + [(1, 0)] * 10 + [(0, 1)] * 0 + [(0, 0)] * 30
        stats = cohen_kappa(pairs)
        self.assertAlmostEqual(stats["percent_agreement"], 0.8, places=4)
        self.assertAlmostEqual(stats["kappa"], 0.5455, places=3)

    def test_empty_is_none(self):
        self.assertIsNone(cohen_kappa([])["kappa"])


class TestDesign(unittest.TestCase):
    def test_template_design_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings.csv"
            write_ratings(path, synthetic_rows())
            data = load_ratings(path)
        report = design_report(data)
        self.assertTrue(report["design_ok"], report["issues"])
        self.assertEqual(report["pair_overlaps"], {"R1-R2": 2, "R1-R3": 2, "R2-R3": 2})
        self.assertEqual(report["cases_per_reviewer"], {"R1": 10, "R2": 10, "R3": 10})

    def test_missing_item_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings.csv"
            rows = [r for r in synthetic_rows() if not (
                r["reviewer"] == "R1" and r["case_id"] == "C01"
                and r["item_id"] == "readability")]
            write_ratings(path, rows)
            data = load_ratings(path)
        report = design_report(data)
        self.assertFalse(report["design_ok"])
        self.assertTrue(any("missing" in issue for issue in report["issues"]))

    def test_compute_includes_pairs_and_pooled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings.csv"
            write_ratings(path, synthetic_rows(disagreements=1))
            summary = compute(load_ratings(path))
        self.assertEqual(summary["status"], "verified")
        self.assertEqual(summary["pooled"]["n"], 30)
        self.assertEqual(len(summary["pairs"]), 3)
        self.assertEqual(summary["design"]["design_ok"], True)

    def test_bad_score_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings.csv"
            rows = synthetic_rows()
            rows[0]["score"] = "yes"
            write_ratings(path, rows)
            with self.assertRaises(ValueError):
                load_ratings(path)


class TestReported(unittest.TestCase):
    def test_reported_summary_is_not_verified(self):
        summary = reported_summary(ROOT / "data/eval/human_review/reported.json")
        self.assertEqual(summary["status"], "author_reported")
        self.assertFalse(summary["computed"])
        self.assertFalse(summary["raw_sheets_imported"])
        self.assertEqual(summary["kappa"], 0.96)
        self.assertEqual(summary["reviewers"], 3)
        self.assertEqual(summary["implied_pairwise_judgements"], 30)


if __name__ == "__main__":
    unittest.main()
