"""Regression tests for schema normalization and annual-leave entitlement."""
from __future__ import annotations

import unittest

from lexflow.elements import ElementSchema
from lexflow.rules import assess_annual_leave, assess_dismissal


class TestEnumNormalization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = ElementSchema()

    def test_unknown_enum_is_missing_not_last_option(self):
        # "不确定" is not one of notice_30d's options; coercing it to the last
        # option ("都没有") would change the legal conclusion.
        field = self.schema.field_any("notice_30d")
        self.assertIsNone(self.schema.normalize(field, "不确定"))

    def test_known_enum_still_normalizes(self):
        field = self.schema.field_any("notice_30d")
        self.assertEqual(self.schema.normalize(field, "提前三十日通知"), "提前三十日通知")


class TestAnnualLeaveEntitlement(unittest.TestCase):
    def test_under_one_year_has_no_statutory_leave(self):
        analysis = assess_annual_leave(
            {"cumulative_work_years": 0.5, "annual_leave_taken": 0,
             "monthly_wage": 10000}, today="2026-11-18")
        self.assertEqual(analysis.metadata.get("entitled"), 0)

    def test_one_year_has_five_days(self):
        analysis = assess_annual_leave(
            {"cumulative_work_years": 1, "annual_leave_taken": 0,
             "monthly_wage": 10000}, today="2026-11-18")
        self.assertEqual(analysis.metadata.get("entitled"), 5)


if __name__ == "__main__":
    unittest.main()


class TestForcedResignation(unittest.TestCase):
    def test_article_38_forced_resignation_gets_n(self):
        analysis = assess_dismissal({
            "who_initiated": "劳动者辞职",
            "forced_resignation_reason": "未依法缴纳社保",
            "dismiss_date": "2026-03-15",
            "start_date": "2021-05-01",
            "monthly_wage": 15000,
            "claim_type": "要求赔偿金",
        }, today="2026-11-18")
        self.assertFalse(analysis.metadata["illegal"])
        self.assertEqual(analysis.metadata["compensation"]["amount"], 75000.0)
        self.assertTrue(any("第38条" in f.conclusion for f in analysis.findings))
