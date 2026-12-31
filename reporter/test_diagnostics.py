import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import coi
from diagnostics import FLOWS, Processes, balances, pressure

FIXTURE = Path(__file__).parent / "fixtures" / "paused-26-7-10.zip"


@unittest.skipUnless(FIXTURE.exists() and FIXTURE.with_name("legacy-26-7-10.zip").exists(), "Private regression snapshots unavailable")
class LiveRegression(unittest.TestCase):
    def setUp(self):
        self.d = coi.capture(FIXTURE)
        self.rows = {r["id"][8:]: r for r in coi.metrics(self.d)}

    def test_collection(self):
        responses = {"api/v1/" + route: json.dumps(self.d[key])
                     for key, route in (coi.ROUTES | coi.OPTIONAL).items()}
        with patch.object(coi, "fetch", side_effect=responses.__getitem__):
            self.assertEqual(coi.capture(), self.d)
        for key in ("stats", "history_monthly"):
            self.assertTrue(set(FLOWS) <= set(coi.ROUTES[key].split("series=")[1].split(",")))

    def test_monthly_peak_is_not_close(self):
        daily = self.d["history_daily"]["products"]
        for key, history in self.d["history_monthly"]["products"].items():
            for i, end in enumerate((51, 81, 111)):
                for level in ("stored", "quantity"):
                    self.assertEqual(max(daily[key][level][end-30:end]), history[level][i-4])
        self.assertEqual(self.rows["Iron"]["balance"][-1], (-9, -9, 0))
        self.assertEqual(self.rows["Water"]["balance"][-1], (78, 71, 7))
        self.assertEqual([sum(r["balance"][i][-1] == 0 for r in self.rows.values())
                          for i in range(3)], [37, 38, 38])
        self.d["history_daily"].pop("start")
        self.assertFalse(balances(self.d, "Product_Iron"))

    def test_disposal_and_sources(self):
        self.assertEqual(self.rows["Slag"]["balance"][-1], (-4, -4, 0))
        self.assertEqual(self.rows["Exhaust"]["balance"][-1], (0, 0, 0))
        text = coi.render(self.d, "product", ["Exhaust", "Water"])
        self.assertIn("Rows sum to 62, reported 0", text)
        self.assertIn("Rows sum to 72, reported 71", text)
        self.assertIn("dumped=62", text)

    def test_food_and_storage(self):
        r = self.rows["Potato"]
        self.assertTrue(r["intermittent"])
        self.assertEqual(r["values"][2], 5)
        self.assertAlmostEqual(r["values"][3], -47 / 12)
        self.assertIsNone(r["cover"])
        self.assertEqual(r["gross"], 2)
        text = coi.render(self.d, "full")
        for phrase in ("97/144", "stored 220 exceeds qty 0", "Vegetables qty 89",
                       "Maintenance qty/use", "Diesel 561/9", "120/63", "38/39"):
            self.assertIn(phrase, text)
        self.assertFalse(pressure(self.rows["MixedMinedMaterial"]))

    def test_observed_links_and_possible_pressure(self):
        graph = Processes(self.d)
        key = ("IronSmeltingT1Coal", "SmeltingFurnaceT1", None)
        self.assertEqual(graph.links[key]["produced"],
                         {"Product_MoltenIron", "Product_Exhaust", "Product_Slag"})
        self.assertEqual(graph.activity["sources", key, "produced", "Product_Exhaust"], 24)
        self.assertNotIn("backpressure", coi.render(self.d, "full"))
        # Synthetic interruption on an observed recipe with accumulating slag.
        h = self.rows["MoltenIron"]["history"]
        h["produced"][-4:-1] = [24, 24, 0]
        slag = self.rows["Slag"]["s"]
        slag.update(stored=24, storageCapacity=24)
        self.d["history_daily"]["products"]["Product_Slag"]["quantity"][-32] = 0
        self.assertIn("Possible | Molten iron output down", coi.render(self.d, "full"))

    def test_changes_and_legacy_counters(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "history.db"
            coi.record(self.d, db)
            self.d["game"]["tick"] += 1
            s = self.rows["Exhaust"]["s"]
            s["produced"][4] += 10
            s["dumped"][4] += 10
            prev = coi.record(self.d, db)
            self.assertIn("M/U/D 10/0/10 | residual +0", coi.render(self.d, "diff", prev=prev))
            prev["stats"]["products"]["Product_Exhaust"].pop("dumped")
            self.assertIn("M/U/D 10/0/-", coi.render(self.d, "diff", prev=prev))
            s["produced"][4] = 0
            self.assertIn("counter decreased", coi.render(self.d, "diff", prev=prev))
            prev["game"]["sessionId"] = "other"
            self.assertIn("Baseline recorded", coi.render(self.d, "diff", prev=prev))

    def test_legacy_live_preview(self):
        old = coi.capture(FIXTURE.with_name("legacy-26-7-10.zip"))
        self.assertEqual(len(old), 7)
        for mode in ("summary", "full", "alerts", "product"):
            text = coi.render(old, mode, ["Potato"])
            self.assertIn("Reconciliation unavailable", text)
        self.assertIn("Net excludes dumping", coi.render(old, "alerts"))

    def test_critical_shortage_and_recovery(self):
        s = self.rows["MechanicalParts"]["s"]
        s.update(quantity=0, stored=0)
        s["consumed"][0] = 6
        self.assertIn("Mechanical Parts at zero", coi.render(self.d, "alerts"))
        s.update(quantity=10)
        self.d["history_daily"]["products"]["Product_MechanicalParts"]["quantity"][-2] = 0
        self.assertIn("Mechanical Parts recovered", coi.render(self.d, "full"))

    def test_zip_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "history.db"
            for mode in ("summary", "alerts", "full", "product"):
                self.assertIn("v2.2", coi.run(mode, ["Iron"], FIXTURE, db))
            self.assertFalse(db.exists())
            out = Path(folder) / "snapshot.zip"
            coi.archive(self.d, out)
            self.assertEqual(coi.capture(out), self.d)
