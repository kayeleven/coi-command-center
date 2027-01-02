import unittest
from types import SimpleNamespace

from island_brief import Brief, comparison, summarize
from maintenance import analyze
from test_coi import data


class BriefTests(unittest.TestCase):
    def brief(self, date="3-4-1", findings=(), reserve=None):
        d = data()
        d["game"]["date"] = date
        monthly = d["history_monthly"]["products"]
        monthly["Product_Electronics"] = {"produced": [0, 777], "consumed": [7, 888],
                                          "consumedByMaintenance": [2, 0, 999]}
        monthly["i"]["consumedByResearch"] = [4, 0, 999]
        summary = summarize(analyze(d, reserve), False, None, {"i": ("Iron", 12, 9)},
                            monthly, findings, ("No comparison.",))
        return Brief(1, summary).text

    def test_periods_missing_zero_and_partial(self):
        text = self.brief(reserve=0)
        self.assertIn("player observation): 0%", text)
        self.assertIn("Electronics made: unknown / unknown / 0", text)
        self.assertIn("Electronics all uses: unknown / unknown / 7", text)
        self.assertIn("Electronics dumped: unknown / unknown / unknown", text)
        self.assertIn("Electronics total: unknown", text)
        self.assertIn("Jan Y3 / Feb Y3 / Mar Y3", text)
        self.assertIn("Electronics: unknown / 2 / 0", text)
        self.assertIn("Iron total: 12 at capture; research use only unknown / 4 / 0", text)
        for partial in ("777", "888", "999"):
            self.assertNotIn(partial, text)

    def test_first_month_and_bounded_sample(self):
        text = self.brief("1-1-15", ["x" * 500] * 30)
        self.assertIn("No completed month", text)
        self.assertIn("player observation): unknown", text)
        self.assertNotIn("Electronics made:", text)
        self.assertNotIn("research use unknown /", text)
        self.assertIn("24 more omitted", text)
        self.assertNotIn("x" * 241, text)

    def test_changes_show_bounds_and_missing_evidence(self):
        before = SimpleNamespace(date="2-12-30", tick=9)
        rows = [("Iron", 12, 9, -3, None, 9, None), ("Copper", 1, 6, 5, 1, 6, 5)]
        delta = SimpleNamespace(new=["A", "B", "C"], removed=["old"], continuing=["D"] * 5,
                                unavailable="")
        text = "\n".join(comparison(before, rows, delta))
        self.assertIn("Dec 30, Year 2, capture started at tick 9", text)
        self.assertIn("3 new, 1 no longer listed, 5 continuing", text)
        self.assertIn("New | A", text)
        self.assertIn("No longer listed | old", text)
        self.assertIn("Continuing | D", text)
        self.assertEqual(text.count(" | "), 3)
        self.assertIn("Copper: 1 to 6 (+5)", text)
        self.assertIn("Iron: 12 to 9 (-3)", text)
        self.assertIn("does not prove recovery", text)
        self.assertIn("unknown", text)

    def test_unavailable_changes_have_no_counts(self):
        before = SimpleNamespace(date="2-12-30", tick=9)
        delta = SimpleNamespace(unavailable="Coverage changed.")
        text = "\n".join(comparison(before, [], delta))
        self.assertIn(delta.unavailable, text)
        self.assertNotIn("0 new", text)
