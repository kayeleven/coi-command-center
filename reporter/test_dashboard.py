import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from dashboard import QApplication, Dashboard, QLabel, QPushButton
    from PySide6.QtTest import QTest
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    raise unittest.SkipTest("Install requirements.txt to exercise the dashboard")

import coi
from maintenance import investigate
from test_coi import data


def snapshot(legacy=False):
    d = data()
    for name, quantity, stored, made, used, maintenance in [
        ("Electronics", 184, 46, 24, 32, 0),
        ("MechanicalParts", 327, 215, 96, 68, 0),
        ("Copper", 82, 58, 0, 26, 0),
    ]:
        key = "Product_" + name
        d["stats"]["products"][key] = dict(quantity=quantity, stored=stored)
        flows = dict(produced=[made, 99], consumed=[used, 99])
        if not legacy:
            flows["consumedByMaintenance"] = [maintenance, 99]
        d["history_monthly"]["products"][key] = flows
    return d


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "Foundry Bay.zip"
        coi.archive(snapshot(), self.path)
        self.window = Dashboard()
        self.addCleanup(self.window.close)
        self.window.show()

    def test_open_observe_and_copy(self):
        w = self.window
        with patch("dashboard.QFileDialog.getOpenFileName", return_value=(str(self.path), "")):
            w.open_button.click()
        self.assertIsNone(w.report.reserve)
        w.reading.setValue(0)
        self.assertIn("Reserve depleted", w.notes.text())
        w.copy.click()
        self.assertEqual(self.app.clipboard().text(), investigate(snapshot(), 0))
        self.assertEqual(w.report.copper.consumed, 26)
        self.assertEqual(w.report.inputs[0].stored, 46)
        labels = " ".join(x.text() for x in w.findChildren(QLabel))
        for text in ("ARCHIVE", "Foundry Bay.zip", "3-4-1", "Tick  10", "3-03", "184"):
            self.assertIn(text, labels)

    def test_type_and_reset(self):
        w = self.window
        w.load(self.path)
        w.reading.selectAll()
        QTest.keyClicks(w.reading, "25")
        self.assertEqual(w.report.reserve, 25)
        next(b for b in w.findChildren(QPushButton) if b.text() == "Reset").click()
        self.assertIsNone(w.report.reserve)
        w.reading.stepUp()
        self.assertEqual(w.report.reserve, 0)

    def test_switch_to_legacy(self):
        w = self.window
        w.load(self.path)
        w.reading.setValue(65)
        legacy = self.path.with_name("legacy.zip")
        coi.archive(snapshot(legacy=True), legacy)
        w.load(legacy)
        self.assertIsNone(w.report.reserve)
        self.assertIsNone(w.report.inputs[0].maintenance)
        self.assertNotIn("No maintenance use", w.notes.text())
        self.assertTrue(any(x.text() == "unknown" for x in w.findChildren(QLabel)))

    def test_invalid_file_and_retry(self):
        w = self.window
        broken = self.path.with_name("broken.zip")
        broken.write_bytes(b"invalid")
        w.load(broken)
        self.assertFalse(w.error.isHidden())
        w.load(self.path)
        self.assertTrue(w.error.isHidden())
        w.reading.setValue(22)
        w.load(broken)
        self.assertIn("Previous snapshot", w.error.text())
        self.assertEqual(w.report.reserve, 22)
