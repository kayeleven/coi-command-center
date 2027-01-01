import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from maintenance import investigate
from test_coi import data, damage_snapshot
import coi


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.stats = {}
        self.history = {}
        self.data = dict(game=dict(date="26-7-10", tick=42),
                         stats=dict(products=self.stats), history_monthly=dict(products=self.history))

    def test_missing_and_partial(self):
        self.history["Product_Copper"] = dict(produced=[0])
        report = investigate(self.data)
        self.assertIn("Reserve at capture: unknown", report)
        self.assertIn("Check the maintenance reserve in game", report)
        self.assertIn("unknown island total, unknown stored | unknown used", report)
        self.assertIn("unknown produced", report)
        self.assertNotIn("Check copper supply", report)
        self.assertNotIn("out of stock", report)
        self.assertNotIn("Reserve depleted", report)

    def test_observed_outage(self):
        for key in ("Product_Electronics", "Product_MechanicalParts"):
            self.stats[key] = dict(quantity=120, stored=1)
            self.history[key] = dict(consumedByMaintenance=[0, 8])
        report = investigate(self.data, 0)
        self.assertIn("0% (player observation)", report)
        self.assertIn("26-7-10", report)
        self.assertEqual(report.count("120 island total, 1 stored | 0 used"), 2)
        self.assertIn("Depot access and delivery to maintenance buildings are unknown", report)
        self.assertNotIn("available now", report)
        self.assertIn("Check demand and deliveries", report)

    def test_empty_input_first(self):
        self.stats["Product_Electronics"] = dict(quantity=4)
        self.stats["Product_MechanicalParts"] = dict(quantity=0)
        report = investigate(self.data, 0)
        self.assertLess(report.index("Mechanical parts: out of stock"), report.index("Check maintenance"))
        self.assertNotIn("Electronics: out of stock", report)

    def test_intermittent_use_and_full_reserve(self):
        self.history["Product_Electronics"] = dict(consumedByMaintenance=[6, 0, 4, 0, 1])
        self.history["Product_MechanicalParts"] = dict(consumedByMaintenance=[3, 0])
        for reserve in (0, 100):
            report = investigate(self.data, reserve)
            self.assertIn("No maintenance use in 26-06: Electronics. One idle month", report)
            self.assertIn("intermittent demand", report)
        report = investigate(self.data, 100)
        self.assertIn("full reserve", report)
        self.assertNotIn("Check demand and deliveries", report)

    def test_copper_context(self):
        self.history["Product_Copper"] = dict(produced=[0, 9], consumed=[3, 0])
        self.stats["Product_Copper"] = dict(quantity=0)
        self.assertIn("Check copper supply", investigate(self.data))
        self.stats["Product_Copper"]["quantity"] = 50
        report = investigate(self.data)
        self.assertIn("Copper: 50 island total | 0 produced, 3 consumed", report)
        self.assertIn("Check replenishment", report)
        self.history["Product_Copper"]["consumed"] = [0, 1]
        self.assertIn("no recorded use", investigate(self.data))
        self.history["Product_Copper"]["produced"] = [9, 0]
        self.assertNotIn("no recorded use", investigate(self.data))

    def test_zero_vs_missing_copper(self):
        self.assertNotIn("Check copper supply", investigate(self.data))
        self.history["Product_Copper"] = dict(produced=[0, 0])
        self.assertIn("Check copper supply", investigate(self.data))

    def test_year_boundary(self):
        self.data["game"]["date"] = "26-1-1"
        self.assertIn("Last complete month: 25-12", investigate(self.data))

    def test_damaged_member_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "damaged.zip"
            coi.archive(data(), path)
            damage_snapshot(path)
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("maintenance.py")), str(path)],
                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Damaged compressed data", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_invalid_zip_cli(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broken.zip"
            path.write_bytes(b"invalid")
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("maintenance.py")), str(path)],
                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not a zip file", result.stderr.lower())
        self.assertNotIn("Traceback", result.stderr)

    def test_invalid_reading(self):
        for value in (-1, 101, float("nan")):
            with self.assertRaises(ValueError):
                investigate(self.data, value)
