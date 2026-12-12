"""Regression tests for the deterministic (no-API) fact extractor.

All cases share one failure mode: a positive keyword matched inside a negated
phrase, or a number regex backtracking into a year.  The rule extractor is the
fallback whenever the model is unavailable, so such mistakes silently inverted
or corrupted case facts.
"""
import unittest
from datetime import date

from lexflow.elements import ElementSchema
from lexflow.extract import Extractor, find_money
from lexflow.llm import NullLLM


class TestMoneyExtraction(unittest.TestCase):
    def test_year_before_salary_is_not_read_as_202(self):
        self.assertEqual(find_money("我2021年5月入职，月薪15000，想要赔偿金"), 15000.0)
        self.assertEqual(find_money("2026年3月15日解除，赔15000元"), 15000.0)
        self.assertEqual(find_money("月薪15000，2021年5月入职"), 15000.0)

    def test_dates_alone_do_not_become_money(self):
        self.assertIsNone(find_money("2026年3月15日解除，我想要赔偿"))

    def test_salary_survives_extraction(self):
        e = Extractor(ElementSchema(), NullLLM(), today=date(2026, 11, 27))
        result = e.extract("我2021年5月入职，月薪15000，想要赔偿金", {}, ["labor_dismissal"])
        self.assertEqual(result["facts"]["monthly_wage"], 15000.0)
        self.assertEqual(result["facts"]["start_date"], "2021-05-01")


class TestNegationExtraction(unittest.TestCase):
    def setUp(self):
        self.e = Extractor(ElementSchema(), NullLLM(), today=date(2026, 11, 27))

    def facts(self, text, claim):
        return self.e.extract(text, {}, [claim])["facts"]

    def test_no_noncompete_agreement(self):
        for text in ("我和公司没有签竞业限制协议",
                     "我没有签竞业协议",
                     "公司没跟我签竞业限制协议"):
            with self.subTest(text=text):
                self.assertEqual(self.facts(text, "labor_noncompete")["noncompete_signed"],
                                 "没有签")

    def test_signed_noncompete_still_works(self):
        self.assertEqual(self.facts("我签了竞业限制协议", "labor_noncompete")["noncompete_signed"],
                         "签了竞业限制协议")

    def test_unpaid_overtime_is_not_paid(self):
        for text in ("公司不给加班费", "公司没有支付加班费", "公司不发加班费"):
            with self.subTest(text=text):
                self.assertEqual(self.facts(text, "labor_overtime")["overtime_paid"],
                                 "没有支付")

    def test_paid_overtime_still_works(self):
        self.assertEqual(self.facts("公司给了加班费", "labor_overtime")["overtime_paid"],
                         "支付了")

    def test_no_overtime_request_is_not_overtime(self):
        facts = self.facts("公司不让我加班", "labor_overtime")
        self.assertEqual(facts["overtime_exists"], "没有")

    def test_overtime_pay_complaint_does_not_negate_overtime(self):
        self.assertEqual(self.facts("公司不给加班费", "labor_overtime")["overtime_exists"], "有")

    def test_no_probation(self):
        self.assertEqual(self.facts("没有试用期", "labor_contract")["probation"], "没有试用期")
        self.assertEqual(self.facts("有试用期", "labor_contract")["probation"], "有试用期")

    def test_annual_leave_not_granted(self):
        self.assertEqual(self.facts("公司三年没让我休年假", "labor_annual_leave")["annual_leave_taken"],
                         0.0)

    def test_injury_application_negation(self):
        facts = self.facts("单位没给我申请工伤认定", "labor_work_injury")
        self.assertEqual(facts["injury_reported"], "还没申请")

    def test_injury_recognition_negation(self):
        facts = self.facts("到现在还没认定工伤", "labor_work_injury")
        self.assertEqual(facts["injury_recognized"], "认定被驳回")

    def test_arbitration_already_filed(self):
        facts = self.facts("我申请仲裁了", "labor_procedure")
        self.assertEqual(facts["arbitration_filed"], "已申请")
        self.assertNotIn("arbitration_result", facts)

    def test_competitor_negation(self):
        self.assertNotIn("new_employer_competitor",
                         self.facts("我没去竞争单位", "labor_noncompete"))


if __name__ == "__main__":
    unittest.main()
