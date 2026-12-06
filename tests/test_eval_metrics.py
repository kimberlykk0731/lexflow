"""Pure scoring functions: no API, no production rules, no network."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

from metrics_v2 import (MISSING, ci, fact_scores, question_scores, revision_score,
                        score_assertions)


class TestFactScores(unittest.TestCase):
    def test_perfect_extraction(self):
        s = fact_scores({"a": 1, "b": "x"}, {"a": 1, "b": "x"},
                        {"a": 1, "b": "x"}, ["a", "b"])
        self.assertEqual(s["correct_coverage"], 1.0)
        self.assertEqual(s["extraction_precision"], 1.0)
        self.assertEqual(s["extraction_recall"], 1.0)
        self.assertEqual(s["missing_or_wrong_critical"], [])

    def test_empty_extraction_has_zero_coverage_but_none_precision(self):
        s = fact_scores({}, {"a": 1}, {"a": 1}, ["a"])
        self.assertEqual(s["correct_coverage"], 0.0)
        self.assertIsNone(s["extraction_precision"])
        self.assertEqual(s["missing_or_wrong_critical"], ["a"])

    def test_partial_and_wrong_value(self):
        s = fact_scores({"a": 1, "b": 999}, {"a": 1, "b": "x"}, {"a": 1, "b": "x"},
                        ["a", "b"])
        self.assertEqual(s["correct_coverage"], 0.5)
        self.assertIn("b", s["incorrect_or_unsupported_keys"])

    def test_extra_key_hurts_precision_but_not_coverage(self):
        s = fact_scores({"a": 1, "z": 5}, {"a": 1}, {"a": 1}, ["a"])
        self.assertEqual(s["correct_coverage"], 1.0)
        self.assertEqual(s["extraction_precision"], 0.5)
        self.assertIn("z", s["incorrect_or_unsupported_keys"])

    def test_hidden_unknown_is_not_in_denominator(self):
        s = fact_scores({"a": 1}, {"a": 1}, {"a": 1, "b": "不清楚"}, ["a", "b"])
        self.assertEqual(s["critical_n"], 1)


class TestQuestionScores(unittest.TestCase):
    def test_repeat_and_missing_question(self):
        s = question_scores(["a", "a", "c"], ["a", "b"], {"c": 1})
        self.assertEqual(s["questions"], 3)
        self.assertEqual(s["unique_questions"], 2)
        self.assertEqual(s["repeat_questions"], 1)
        self.assertEqual(s["repeat_rate"], 1 / 3)
        self.assertEqual(s["inquiry_recall"], 0.5)  # b was required but never asked

    def test_opening_fact_is_not_required_to_be_asked(self):
        s = question_scores([], ["a"], {"a": 1})
        # Nothing is left to ask, so recall has no denominator.
        self.assertIsNone(s["inquiry_recall"])

    def test_no_questions_has_no_repeat_rate(self):
        s = question_scores([], [], {})
        self.assertIsNone(s["repeat_rate"])


class TestAssertions(unittest.TestCase):
    def test_contains_numeric_tolerance_and_missing(self):
        analysis = {"case_type": "c", "findings": [
            {"id": "F1", "conclusion": "补偿 12000 元"}],
            "metadata": {"claims": ["c"]}, "gaps": ["缺日期"]}
        gold = [
            {"claim": "c", "path": "finding:F1", "expected": True, "applicable": True},
            {"claim": "c", "path": "finding_text:F1", "expected": "补偿", "match": "contains",
             "applicable": True},
            {"claim": "c", "path": "finding_money:F1", "expected": 12000, "tolerance": 0.5,
             "applicable": True},
            {"claim": "c", "path": "finding_money:F1", "expected": 999, "applicable": True},
            {"claim": "c", "path": "gap_contains:缺日期", "expected": True, "applicable": True},
            {"claim": "c", "path": "gap_contains:不存在", "expected": True, "applicable": True},
        ]
        rows = score_assertions(analysis, gold)
        self.assertTrue(rows[0]["ok"])
        self.assertTrue(rows[1]["ok"])
        self.assertTrue(rows[2]["ok"])
        self.assertFalse(rows[3]["ok"])
        self.assertTrue(rows[4]["ok"])
        self.assertFalse(rows[5]["ok"])
        self.assertTrue(rows[5]["present"])

    def test_non_applicable_is_not_scored(self):
        analysis = {"case_type": "c", "findings": [], "metadata": {"claims": ["c"]}}
        rows = score_assertions(analysis, [
            {"claim": "c", "path": "finding:F1", "expected": True, "applicable": False}])
        self.assertIsNone(rows[0]["ok"])


class TestRevisionScore(unittest.TestCase):
    def test_affected_and_unaffected_checks(self):
        before = {"case_type": "c", "findings": [],
                  "metadata": {"claims": ["c"], "per_claim": {"c": {"a": 1, "b": 2}}}}
        after = {"case_type": "c", "findings": [],
                 "metadata": {"claims": ["c"], "per_claim": {"c": {"a": 2, "b": 2}}}}
        gold = [
            {"claim": "c", "path": "a", "expected": 2, "depends": ["wage"],
             "applicable": True},
            {"claim": "c", "path": "b", "expected": 2, "applicable": True},
        ]
        s = revision_score(before, after, gold, {"wage": 2}, {"wage": 2}, {"wage": 2})
        self.assertTrue(s["corrected_facts_ok"])
        self.assertEqual(s["affected_checks"], 1)
        self.assertTrue(s["affected_outcomes_ok"])
        self.assertEqual(s["unaffected_checks"], 1)
        self.assertTrue(s["unaffected_preserved"])

    def test_wrong_corrected_fact_fails(self):
        s = revision_score({}, {}, [], {"wage": 2}, {"wage": 1}, {"wage": 2})
        self.assertFalse(s["corrected_facts_ok"])
        self.assertIsNone(s["affected_outcomes_ok"])


class TestCI(unittest.TestCase):
    def test_empty_and_single(self):
        self.assertEqual(ci([])["n_cases"], 0)
        single = ci([0.5])
        self.assertEqual(single["mean"], 0.5)
        self.assertEqual(single["lo"], 0.5)
        self.assertEqual(single["hi"], 0.5)

    def test_all_same_values_collapse(self):
        out = ci([1.0] * 10)
        self.assertEqual((out["lo"], out["mean"], out["hi"]), (1.0, 1.0, 1.0))

    def test_bounds_are_ordered_and_deterministic(self):
        values = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
        first, second = ci(values), ci(values)
        self.assertEqual(first, second)
        self.assertLessEqual(first["lo"], first["mean"])
        self.assertLessEqual(first["mean"], first["hi"])
        self.assertEqual(first["n_cases"], 6)

    def test_none_values_are_ignored(self):
        self.assertEqual(ci([None, 0.5, None])["n_cases"], 1)


if __name__ == "__main__":
    unittest.main()
