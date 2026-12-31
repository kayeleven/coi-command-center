import unittest

from maintenance import investigate


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(game=dict(date="26-7-10", tick=42),
                         stats=dict(products={}), history_monthly=dict(products={}))

    def test_missing_and_partial(self):
        self.data["history_monthly"]["products"]["Product_Copper"] = dict(produced=[14])
        report = investigate(self.data)
        self.assertIn("Reserve at capture: unknown", report)
        self.assertIn("unknown on hand | unknown used", report)
        self.assertIn("monthly history): unknown", report)
        self.assertNotIn("Reserve depleted", report)

    def test_observed_outage(self):
        for key in ("Product_Electronics", "Product_MechanicalParts"):
            self.data["stats"]["products"][key] = dict(quantity=12)
            self.data["history_monthly"]["products"][key] = dict(consumedByMaintenance=[0, 8])
        report = investigate(self.data, 0)
        self.assertIn("0% (player observation)", report)
        self.assertIn("26-7-10", report)
        self.assertEqual(report.count("12 on hand | 0 used"), 2)
        self.assertIn("Check demand and deliveries", report)

    def test_invalid_reading(self):
        for value in (-1, 101, float("nan")):
            with self.assertRaises(ValueError):
                investigate(self.data, value)
