"""Before/after diff used by the UI's "impact of the latest correction" card."""
import unittest

from lexflow.impact import change_impact, conclusion_amount


def payload(revision, amount=None, rate=None, changed=None):
    metadata = {}
    if amount is not None:
        metadata["compensation"] = {"ok": True, "amount": amount, "multiplier": 2}
    return {"revision": revision, "changed": changed or [],
            "analysis": {"metadata": metadata},
            "coverage": {"rate": rate} if rate is not None else {}}


class TestChangeImpact(unittest.TestCase):
    def test_amount_change_is_reported(self):
        diff = change_impact(payload(13, 150000, 0.85, ["start_date"]),
                             payload(14, 120000, 0.85, ["start_date"]))
        self.assertEqual(diff["previous_amount"], 150000)
        self.assertEqual(diff["amount"], 120000)
        self.assertEqual(diff["revision"], 14)
        self.assertEqual(diff["changed"], ["start_date"])

    def test_no_revision_change_means_no_card(self):
        self.assertIsNone(change_impact(payload(14, 120000), payload(14, 120000)))

    def test_unchanged_amount_and_coverage_is_not_shown(self):
        self.assertIsNone(change_impact(payload(3, 10000, 0.5), payload(4, 10000, 0.5)))

    def test_coverage_change_alone_is_shown(self):
        diff = change_impact(payload(3, None, 0.5), payload(4, None, 0.75))
        self.assertIsNone(diff["amount"])
        self.assertEqual(diff["rate"], 0.75)

    def test_per_claim_calculators_are_summed(self):
        p = {"analysis": {"metadata": {"per_claim": {
            "labor_overtime": {"calculation": {"ok": True, "amount": 1200}},
            "labor_double_pay": {"calculation": {"ok": True, "amount": 800}},
            "labor_wage": {"calculation": {"ok": False}},
        }}}}
        self.assertEqual(conclusion_amount(p), 2000)


if __name__ == "__main__":
    unittest.main()
