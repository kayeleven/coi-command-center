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
        self.assertIn("Jul 10, Year 26", report)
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
            self.assertIn("No maintenance use in Jun Y26: Electronics.", report)
            self.assertIn("intermittent demand", report)
        report = investigate(self.data, 100)
        self.assertIn("full reserve", report)
        self.assertNotIn("Check demand and deliveries", report)

    def test_missing_history_and_one_measured_zero(self):
        self.assertNotIn("No maintenance use", investigate(self.data))
        self.history["Product_Electronics"] = dict(consumedByMaintenance=[0, 77])
        report = investigate(self.data)
        self.assertIn("No maintenance use in Jun Y26: Electronics.", report)
        self.assertIn("Mechanical parts | unknown | unknown | unknown", report)
        self.assertIn("Electronics | unknown | unknown | 0", report)

    def test_first_game_months(self):
        self.data["game"]["date"] = "1-1-1"
        report = investigate(self.data)
        self.assertIn("Last complete month: —", report)
        self.assertIn("Electronics | — | — | —", report)
        self.data["game"]["date"] = "1-2-30"
        report = investigate(self.data)
        self.assertIn("Feb 30, Year 1", report)
        self.assertIn("completed month | — | — | Jan Y1", report)
        self.assertIn("Electronics | — | — | unknown", report)
        self.assertEqual(self.data["game"]["date"], "1-2-30")

    def test_closed_history_crosses_year(self):
        self.data["game"]["date"] = "26-2-1"
        self.history["Product_Electronics"] = dict(consumedByMaintenance=[1, 0, 8, 99])
        report = investigate(self.data)
        self.assertIn("Nov Y25 | Dec Y25 | Jan Y26", report)
        self.assertIn("Electronics | 1 | 0 | 8", report)

    def test_gap_threshold_and_reserve_context(self):
        key = "Product_Electronics"
        self.history[key] = dict(consumedByMaintenance=[4] * 6 + [0, 0, 0, 15])
        for reserve, advice in [(0, "Reserve depleted"), (None, "Check the maintenance reserve"),
                                (100, "full reserve"), (42, "Check maintenance demand")]:
            report = investigate(self.data, reserve)
            self.assertIn("Established interruption | Maintenance use of Electronics absent for at least 3 completed months", report)
            self.assertIn(advice, report)
        self.assertNotIn("Check demand and deliveries", investigate(self.data, 100))

    def test_alert_and_report_agree(self):
        from diagnostics import Processes, diagnostics
        for closed, expected in [
            ([1] * 6 + [0] * n, "Established interruption") for n in (3, 6, 7, 12)
        ] + [
            ([1] * 5 + [0] * 3, "Possible interruption"),
            ([1] * 3 + [0] * 3, "Possible interruption"),
            ([1] * 6 + [0, None, 0], None),
            ([1] * 6 + [0, 0], None),
            ([0] * 12, "Limited history"),
            ([1] * 6 + [0] * 10 + [1, 1] + [0] * 3, "Limited history"),
            ([1] + [0] * 10 + [1] + [0] * 3, "Intermittent demand"),
        ]:
            with self.subTest(closed=closed):
                d = data()
                series = closed + [5]
                d["stats"]["products"]["i"]["consumedByMaintenance"] = [0, 0, 0, 1, 1]
                d["history_monthly"]["products"]["i"]["consumedByMaintenance"] = series
                alerts = diagnostics(list(coi.metrics(d)), Processes(d), full=True)
                self.history["Product_Electronics"] = dict(consumedByMaintenance=series)
                report = investigate(self.data, 0)
                if expected:
                    self.assertIn(expected + " | Maintenance use of Iron", " ".join(alerts))
                    self.assertIn(expected + " | Maintenance use of Electronics", report)
                    self.assertIn("Reserve depleted", report)
                else:
                    self.assertNotIn("Maintenance use of Iron absent", " ".join(alerts))
                    self.assertNotIn("Maintenance use of Electronics absent", report)

    def test_baseline_counts_and_partial_data(self):
        for prior, detail in [([2]*6, "6 of 6 known prior months"),
                              ([2]*6 + [0, None, 2], "7 of 8 known prior months showed use (1 missing)"),
                              ([], "No prior usage data available")]:
            self.history["Product_Electronics"] = dict(consumedByMaintenance=prior + [0]*12 + [3])
            report = investigate(self.data, 0)
            self.assertIn("at least 12 completed months", report)
            self.assertIn(detail, report)
            self.assertNotIn("intermittent demand", report)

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
        self.assertIn("Last complete month: Dec Y25", investigate(self.data))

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
