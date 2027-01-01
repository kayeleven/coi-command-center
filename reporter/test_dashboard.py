import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from dashboard import QApplication, Dashboard, QLabel, QPushButton
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QPoint, Qt, QMimeData, QUrl
    from PySide6.QtGui import QWheelEvent, QDragEnterEvent, QDropEvent
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    raise unittest.SkipTest("Install requirements.txt to exercise the dashboard")

import coi
from maintenance import investigate
from test_coi import data, damage_snapshot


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
        w.reading.setText("0")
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
        self.assertEqual(w.reading.text(), "")
        self.assertFalse(w.minus.isEnabled())
        self.assertTrue(w.reading.placeholderText())
        w.reading.selectAll()
        QTest.keyClicks(w.reading, "25")
        self.assertEqual(w.report.reserve, 25)
        next(b for b in w.findChildren(QPushButton) if b.text() == "Reset").click()
        self.assertIsNone(w.report.reserve)
        QTest.mouseClick(w.plus, Qt.LeftButton, pos=QPoint(5, 20))
        self.assertEqual(w.report.reserve, 0)
        QTest.mouseClick(w.plus, Qt.LeftButton, pos=QPoint(35, 20))
        self.assertEqual(w.report.reserve, 1)
        QTest.mouseClick(w.minus, Qt.LeftButton, pos=QPoint(5, 20))
        self.assertEqual(w.report.reserve, 0)

    def test_hold_snaps_and_release_does_not_add_one(self):
        w = self.window
        w.load(self.path)
        for button, expected in [(w.plus, [15, 20]), (w.minus, [10, 5])]:
            w.reading.setText("12.5")
            changes = []
            w.reading.textChanged.connect(changes.append)
            QTest.mousePress(button, Qt.LeftButton)
            for _ in range(100):
                QTest.qWait(20)
                if len(changes) >= 2:
                    break
            QTest.mouseRelease(button, Qt.LeftButton)
            self.assertEqual([int(x) for x in changes[:2]], expected)
            self.assertEqual(w.report.reserve % 5, 0)
            w.reading.textChanged.disconnect(changes.append)
            w.reading.setText("50")
            button.click()
            self.assertEqual(w.report.reserve, 51 if button is w.plus else 49)

    def test_wheel_without_focus(self):
        w = self.window
        w.load(self.path)
        w.open_button.setFocus()
        pos = w.reading.rect().center()
        for delta, expected in [(-120, None), (60, None), (60, 0), (240, 2), (-120, 1),
                                (-240, 0), (12000, 100), (120, 100)]:
            event = QWheelEvent(pos, w.reading.mapToGlobal(pos), QPoint(), QPoint(0, delta),
                                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            self.app.sendEvent(w.reading, event)
            self.assertTrue(event.isAccepted())
            self.assertEqual(w.report.reserve, expected)

    def test_reserve_limits(self):
        w = self.window
        w.load(self.path)
        QTest.keyClicks(w.reading, "100")
        self.assertFalse(w.plus.isEnabled())
        self.assertEqual(w.report.reserve, 100)
        w.reading.clear()
        self.assertIsNone(w.report.reserve)
        QTest.keyClicks(w.reading, "12.5")
        w.minus.click()
        self.assertEqual(w.report.reserve, 11.5)

    def test_minimum_width_and_welcome_text(self):
        w = self.window
        for path in (None, self.path):
            if path:
                w.load(path)
            w.resize(350, 420)
            self.app.processEvents()
            self.assertEqual(w.scroll.horizontalScrollBar().maximum(), 0)
            for line in w.scroll.widget().findChildren(QLabel):
                if path is None or not line.wordWrap():
                    self.assertGreaterEqual(line.width(), line.sizeHint().width(), line.text())
                    self.assertGreaterEqual(line.height(), line.sizeHint().height(), line.text())

    def test_switch_to_legacy(self):
        w = self.window
        w.load(self.path)
        w.reading.setText("65")
        legacy = self.path.with_name("legacy.zip")
        coi.archive(snapshot(legacy=True), legacy)
        w.load(legacy)
        self.assertIsNone(w.report.reserve)
        self.assertIsNone(w.report.inputs[0].maintenance)
        self.assertNotIn("No maintenance use", w.notes.text())
        self.assertTrue(any(x.text() == "unknown" for x in w.findChildren(QLabel)))

    def test_damaged_member_and_retry(self):
        w = self.window
        w.load(self.path)
        damaged = self.path.with_name("damaged.zip")
        coi.archive(snapshot(), damaged)
        damage_snapshot(damaged)
        w.load(damaged)
        self.assertIn("Damaged compressed data", w.error.text())
        self.assertIn("Previous snapshot", w.error.text())
        w.load(self.path)
        self.assertTrue(w.error.isHidden())

    def test_edit_and_copy_after_failed_page_build(self):
        w = self.window
        w.load(self.path)
        original = w.reading
        original.setText("22")
        bad = snapshot()
        bad["stats"]["products"]["Product_Copper"]["quantity"] = "invalid"
        path = self.path.with_name("malformed.zip")
        coi.archive(bad, path)
        w.load(path)
        self.assertIn("Previous snapshot", w.error.text())
        self.assertIs(w.reading, original)
        original.setText("0")
        self.assertEqual(w.dial.reading, 0)
        self.assertIn("Reserve depleted", w.notes.text())
        w.copy.click()
        self.assertEqual(self.app.clipboard().text(), investigate(snapshot(), 0))

    def test_drop_over_reserve(self):
        w = self.window
        w.load(self.path)
        self.app.processEvents()
        w.reading.setText("22")
        self.assertFalse(w.reading.acceptDrops())
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.path))])
        pos = w.reading.mapTo(w, w.reading.rect().center())
        for event_type in (QDragEnterEvent, QDropEvent):
            event = event_type(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            self.app.sendEvent(w, event)
            self.assertTrue(event.isAccepted())
        self.assertIsNone(w.report.reserve)

    def test_invalid_file_and_retry(self):
        w = self.window
        broken = self.path.with_name("broken.zip")
        broken.write_bytes(b"invalid")
        w.load(broken)
        self.assertFalse(w.error.isHidden())
        w.load(self.path)
        self.assertTrue(w.error.isHidden())
        w.reading.setText("22")
        w.load(broken)
        self.assertIn("Previous snapshot", w.error.text())
        self.assertEqual(w.report.reserve, 22)
