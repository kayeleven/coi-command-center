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
            flows["consumedByMaintenance"] = [12, 6, maintenance, 99]
        d["history_monthly"]["products"][key] = flows
    return d


def island_snapshot():
    d = data()
    for series in d.values():
        series["date"] = "8-2-10"
        series["products"] = [] if series is d["products"] else {}
    for name, total, made, used in [
        ("Coal", 0, 30, 45), ("Copper", 82, 40, 56), ("Copper ore", 430, 120, 110),
        ("Diesel", 205, 70, 62), ("Electronics", 9, 8, 10), ("Glass", 0, 0, 0),
        ("Iron", 384, 130, 125), ("Mechanical parts", 129, 48, 42),
        ("Sand", 291, 95, 80), ("Water", 1220, 500, 420),
    ]:
        key = "Product_" + name.title().replace(" ", "")
        d["products"]["products"].append(dict(id=key, name=name))
        d["stats"]["products"][key] = dict(quantity=total, stored=total * 3 // 4,
                                            storageCapacity=1500, produced=[0, made, 0, 0, made],
                                            consumed=[0, used, 0, 0, used])
        d["history_daily"]["products"][key] = dict(quantity=[total, total, total])
        d["history_monthly"]["products"][key] = dict(
            produced=[made, made * 2, made, made // 2, made, made, 999],
            consumed=[used, used, used, used, used * 2, used, 999], dumped=[0]*7)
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

    def wait_for_live(self):
        for _ in range(150):
            QTest.qWait(20)
            if not self.window.poll.isActive():
                return
        self.fail("Live request did not finish")

    def capture_live(self, data):
        with patch("dashboard.capture", return_value=data) as collect:
            self.window.live.click()
            self.wait_for_live()
            collect.assert_called_once_with()

    def test_copy_label_stays_consistent_across_tabs(self):
        w = self.window
        self.capture_live(island_snapshot())
        for index, name in [(0, "Maintenance"), (1, "Island"), (0, "Maintenance")]:
            w.tabs.setCurrentIndex(index)
            self.assertEqual(w.copy.text(), "Copy report")
            self.assertIn(name, w.copy.toolTip())

    def test_island_findings_and_history(self):
        w = self.window
        d = island_snapshot()
        self.capture_live(d)
        w.tabs.setCurrentIndex(1)
        island = w.island
        first = island.alerts.messages[0]
        self.assertIn("Coal at zero", first)
        self.assertIn(first, coi.render(d, "alerts"))
        self.assertEqual(island.products.rowCount(), 10)
        island.search.setText("Product_CopperOre")
        self.assertEqual(island.title.text(), "Copper ore")
        self.assertEqual(island.history.item(0, 0).text(), "Aug Y7")
        self.assertEqual(island.history.item(5, 0).text(), "Jan Y8")
        self.assertEqual(island.history.item(5, 1).text(), "120")
        w.copy.click()
        self.assertIn(first, self.app.clipboard().text())
        island.search.setText("nothing")
        self.assertIsNone(island.selected_id())
        self.assertEqual(island.history.rowCount(), 0)

    def test_island_resource_views(self):
        w = self.window
        d = island_snapshot()
        sources = d["sources"]
        sources["names"] = {"r": "Smelt <ore>", "m": "Furnace"}
        sources["products"]["Product_Copper"] = dict(
            produced=dict(total=40, rows=[dict(recipe="r", machine="m", quantity=40)]),
            consumed=dict(total=56, rows=[dict(type="Assembly", quantity=14)]))
        d["sources_current"]["products"]["Product_Copper"] = dict(
            produced=dict(total=0, rows=[]),
            consumed=dict(total=7, rows=[dict(type="Wiring", quantity=7)]))
        self.capture_live(d)
        w.tabs.setCurrentIndex(1)
        panel = w.island
        panel.search.setText("Product_Copper")
        self.assertTrue(panel.history.isVisible())
        QTest.mouseClick(panel.views, Qt.LeftButton, pos=panel.views.tabRect(1).center())
        self.assertTrue(panel.breakdown.isVisible())
        text = panel.breakdown.toPlainText()
        self.assertIn("Jan Y8", text)
        self.assertIn("Smelt <ore>\nFurnace", text)
        self.assertIn("100.0%", text)
        self.assertIn("Partial through Feb 10, Year 8", text)
        self.assertIn("Total 0", text)
        panel.views.setCurrentIndex(2)
        text = panel.breakdown.toPlainText()
        self.assertIn("Rows sum to 14, reported 56", text)
        self.assertNotIn("25.0%", text)
        self.assertIn("Wiring", text)
        self.assertNotIn("Furnace", text)
        d["sources_current"]["products"].clear()
        d["game"]["tick"] += 1
        self.capture_live(d)
        self.assertEqual(panel.selected_id(), "Product_Copper")
        self.assertEqual(panel.views.currentIndex(), 2)
        self.assertNotIn("Wiring", panel.breakdown.toPlainText())
        self.assertIn("Assembly", panel.breakdown.toPlainText())
        panel.search.setText("Coal")
        self.assertNotIn("Assembly", panel.breakdown.toPlainText())
        self.assertIn("Total unknown", panel.breakdown.toPlainText())
        panel.search.setText("no matches")
        self.assertEqual(panel.breakdown.toPlainText(), "")

    def test_compact_recipe_labels_and_dumping(self):
        d = island_snapshot()
        recipe = "Copper + Coal → Plate + Slag + Exhaust"
        for period in ("sources", "sources_current"):
            src = d[period]
            src["names"] = {"r": recipe, "m": "Press", "s": "Ore + Coal → Copper + Slag"}
            src["products"]["Product_Copper"] = dict(
                consumed=dict(total=10, rows=[dict(recipe="r", machine="m", quantity=14)]),
                produced=dict(total=10, rows=[dict(recipe="s", machine="m", quantity=14)]))
        d["history_monthly"]["products"]["Product_Copper"]["dumped"] = [4, 2]
        self.capture_live(d)
        self.window.tabs.setCurrentIndex(1)
        panel = self.window.island
        panel.search.setText("Product_Copper")
        panel.views.setCurrentIndex(2)
        text = panel.breakdown.toPlainText()
        self.assertIn("→ Plate (Slag, Exhaust)", text)
        self.assertNotIn("Copper + Coal", text)
        self.assertIn("Press", text)
        self.assertEqual(text.count("matches 4 dumped"), 1)
        self.assertEqual(text.count("Check disposal or rounding"), 1)
        self.assertNotIn("%", text)
        self.assertEqual(panel.breakdown.document().find("Plate").charFormat().toolTip(), recipe)
        panel.views.setCurrentIndex(1)
        self.assertIn("Ore + Coal →", panel.breakdown.toPlainText())
        self.assertNotIn("matches 4 dumped", panel.breakdown.toPlainText())

    def test_archive_attribution_and_first_month(self):
        d = data()
        for entry in d.values():
            entry["date"] = "1-1-5"
        d["sources_current"]["products"]["i"]["consumed"]["rows"].append(dict(type="fuel", quantity=3))
        path = self.path.with_name("first.zip")
        coi.archive(d, path)
        self.window.load(path)
        self.window.tabs.setCurrentIndex(1)
        panel = self.window.island
        panel.views.setCurrentIndex(2)
        text = panel.breakdown.toPlainText()
        self.assertIn("No completed month", text)
        self.assertNotIn("Rows sum", text)
        self.assertEqual(text.count("50.0%"), 2)
        panel.views.setCurrentIndex(0)
        self.assertTrue(panel.history.isVisible())
        self.assertFalse(panel.breakdown.isVisible())

    def test_island_layout_and_readable_findings(self):
        w = self.window
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(1)
        island = w.island
        for width in (w.width(), w.minimumWidth()):
            w.resize(width, w.height())
            self.app.processEvents()
            self.assertEqual(island.count.x(), island.products.x())
            self.assertLess(island.count.geometry().right(), island.search.x())
            self.assertEqual(island.search.geometry().right(), island.products.geometry().right())
            self.assertLess(island.search.geometry().right(), island.history.x())
            self.assertEqual(island.title.x(), island.history.x())
            self.assertLess(w.live.x(), w.open_button.x())
        text = island.alerts.toPlainText()
        self.assertNotIn(" | ", text)
        self.assertIn("months without supply", text)
        self.assertIn("Copper total 82", text)
        island.alerts.set_findings(["Observed | <b>Ore</b> & coal"])
        self.assertIn("<b>Ore</b> & coal", island.alerts.toPlainText())

    def test_island_table_focus_contrast(self):
        w = self.window
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(1)

        def border_luminance(table):
            image = table.grab().toImage()
            color = image.pixelColor(image.width() // 2, 0)
            channels = (color.redF(), color.greenF(), color.blueF())
            return sum(weight * (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
                       for weight, c in zip((0.2126, 0.7152, 0.0722), channels))

        for table in (w.island.products, w.island.history):
            w.island.search.setFocus()
            self.app.processEvents()
            normal = border_luminance(table)
            table.setFocus(Qt.TabFocusReason)
            self.app.processEvents()
            focused = border_luminance(table)
            self.assertGreaterEqual((focused + 0.05) / (normal + 0.05), 3)

    def test_island_sort_and_refresh(self):
        w = self.window
        d = island_snapshot()
        self.capture_live(d)
        w.tabs.setCurrentIndex(1)
        island = w.island
        island.products.sortItems(2, Qt.DescendingOrder)
        self.assertEqual(island.products.item(0, 0).text(), "Water")
        island.search.setText("copper")
        island.products.selectRow(next(i for i in range(10) if island.products.item(i, 0).text() == "Copper"))
        updated = island_snapshot()
        updated["stats"]["products"]["Product_Copper"]["quantity"] = 501
        self.capture_live(updated)
        self.assertEqual(w.tabs.currentIndex(), 1)
        self.assertEqual(island.search.text(), "copper")
        self.assertEqual(island.selected_id(), "Product_Copper")
        self.assertEqual(island.products.item(island.products.currentRow(), 2).text(), "501")
        self.assertEqual(island.title.text(), "Copper")
        island.products.sortItems(0, Qt.DescendingOrder)
        visible = [island.products.item(i, 0).text() for i in range(10)
                   if not island.products.isRowHidden(i)]
        self.assertEqual(visible, ["Copper ore", "Copper"])
        self.assertEqual(island.selected_id(), "Product_Copper")

    def test_failed_catalog_keeps_both_views_and_clipboard(self):
        w = self.window
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(1)
        w.copy.click()
        copied = self.app.clipboard().text()
        original = w.report
        bad = snapshot()
        bad["products"]["products"] = 42
        path = self.path.with_name("bad-catalog.zip")
        coi.archive(bad, path)
        w.load(path)
        self.assertIn("Previous snapshot", w.error.text())
        self.assertIs(w.report, original)
        w.copy.click()
        self.assertEqual(self.app.clipboard().text(), copied)
        self.assertEqual(w.island.products.rowCount(), 10)

    def test_island_refresh_retains_scroll(self):
        w = self.window
        w.resize(940, 510)
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(1)
        self.app.processEvents()
        bars = [x.verticalScrollBar() for x in (w.island.alerts, w.island.products)]
        for bar in bars:
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(bar.maximum())
        positions = [bar.value() for bar in bars]
        height = w.height()
        self.capture_live(island_snapshot())
        self.assertEqual([bar.value() for bar in bars], positions)

        w.tabs.setCurrentIndex(0)
        self.capture_live(island_snapshot())
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(1)
        self.app.processEvents()
        self.assertEqual(w.height(), height)
        self.assertEqual([bar.value() for bar in bars], positions)

    def test_island_search_ignores_id_prefix(self):
        self.capture_live(island_snapshot())
        island = self.window.island
        island.search.setText("pro")
        self.assertIsNone(island.selected_id())
        for query in ("copperore", "Product_CopperOre"):
            island.search.setText(query)
            self.assertEqual(island.selected_id(), "Product_CopperOre")

    def test_unknown_sorts_after_zero_and_positive_values(self):
        d = island_snapshot()
        del d["stats"]["products"]["Product_Glass"]["stored"]
        self.capture_live(d)
        self.window.tabs.setCurrentIndex(1)
        self.app.processEvents()
        table = self.window.island.products
        header = table.horizontalHeader()
        point = QPoint(header.sectionViewportPosition(1) + 10, header.height() // 2)
        orders = set()
        for _ in range(2):
            QTest.mouseClick(header.viewport(), Qt.LeftButton, pos=point)
            self.assertEqual(header.sortIndicatorSection(), 1)
            order = header.sortIndicatorOrder()
            orders.add(order)
            self.assertEqual(table.item(9, 1).text(), "unknown")
            self.assertEqual(table.item(8 if order == Qt.DescendingOrder else 0, 1).text(), "0")
        self.assertEqual(orders, {Qt.AscendingOrder, Qt.DescendingOrder})

    def test_partial_archive_explorer(self):
        w = self.window
        w.load(self.path)
        w.reading.setText("50")
        w.tabs.setCurrentIndex(1)
        w.island.search.setText("copper")
        self.assertIn("unavailable", w.island.alerts.toPlainText())
        self.assertEqual(w.island.history.item(5, 1).text(), "0")
        self.assertEqual(w.island.history.item(5, 3).text(), "unknown")
        w.tabs.setCurrentIndex(0)
        self.assertEqual(w.report.reserve, 50)

    def test_changes_live_archive_failure_and_repeat(self):
        w = self.window
        first = island_snapshot()
        first["game"]["date"] = "7-12-30"
        self.capture_live(first)
        w.tabs.setCurrentIndex(2)
        view = w.changes
        self.assertIn("Baseline recorded", view.report)
        self.capture_live(first)
        self.assertIn("Same game tick", view.report)
        w.load(self.path)
        self.assertIn("Archives are excluded", view.report)
        current = island_snapshot()
        current["game"].update(tick=20, date="8-1-1", isPaused=True)
        current["stats"]["products"]["Product_Copper"].update(quantity=0, stored=0)
        self.capture_live(current)
        self.assertIn("1 game day\n", view.report)
        self.assertIn("New | Observed | Copper at zero", view.report)
        self.assertIn("Copper | 82 | 0 | -82 | 61 | 0 | -61", view.report)
        self.assertTrue(view.products.isVisible())
        self.assertEqual(view.products.item(0, 3).text(), "-82")
        result = view.report
        self.capture_live(current)
        self.assertEqual(view.report, result)
        with patch("dashboard.capture", side_effect=OSError("offline")):
            w.live.click()
            self.wait_for_live()
        w.copy.click()
        self.assertEqual(self.app.clipboard().text(), result)
        later = island_snapshot()
        later["game"].update(tick=30, date="8-1-1")
        self.capture_live(later)
        self.assertIn("same game day", view.report)
        self.assertIn("No longer listed | Observed | Copper at zero", view.report)
        self.assertIn("Copper | 0 | 82 | 82", view.report)
        self.assertIn("does not confirm service recovery", view.report)

    def test_changes_reset_and_missing_evidence(self):
        w = self.window
        self.capture_live(island_snapshot())
        for fields in [dict(sessionId="B", tick=11), dict(gameId="2", tick=12),
                       dict(tick=3), dict(tick=5, date="8-1-30")]:
            current = island_snapshot()
            current["game"] = dict(w.data["game"], **fields)
            self.capture_live(current)
            self.assertIn("New baseline", w.changes.report)
        current["game"]["tick"] = 6
        del current["stats"]["products"]["Product_Copper"]["stored"]
        self.capture_live(current)
        self.assertIn("Copper | 82 | 82 | 0 | 61 | unknown | unknown", w.changes.report)
        self.assertIn("cannot be compared", w.changes.report)
        del current["game"]["sessionId"]
        self.capture_live(current)
        self.assertIn("Missing session", w.changes.report)

    def test_changes_incomplete_history_and_product_coverage(self):
        self.capture_live(island_snapshot())
        partial = island_snapshot()
        partial["game"]["tick"] += 1
        del partial["history_monthly"]["products"]["Product_Copper"]["dumped"]
        self.capture_live(partial)
        self.assertIn("cannot be compared", self.window.changes.report)
        reduced = island_snapshot()
        reduced["game"]["tick"] += 2
        del reduced["stats"]["products"]["Product_Copper"]
        self.capture_live(reduced)
        self.assertIn("Copper | 82 | unknown | unknown", self.window.changes.report)
        self.capture_live(dict(island_snapshot(), game=dict(reduced["game"], tick=13)))
        self.assertIn("cannot be compared", self.window.changes.report)

    def test_changes_service_and_source_coverage(self):
        for missing in ("service", "sources"):
            with self.subTest(missing=missing):
                for tick in (10, 11):
                    d = island_snapshot()
                    d["game"].update(tick=tick, sessionId=missing)
                    history = d["history_monthly"]["products"]["Product_Copper"]
                    if missing == "service" and tick == 10:
                        history["consumedByMaintenance"] = [2] * 6 + [0] * 4
                    if missing == "sources":
                        history["produced"] = [80] * 5 + [20, 0]
                        if tick == 10:
                            for product, side in [("Product_Copper", "produced"), ("Product_Coal", "consumed")]:
                                d["sources"]["products"][product] = {
                                    side: dict(rows=[dict(recipe="smelt", quantity=20)])}
                    self.capture_live(d)
                    if tick == 10:
                        expected = "Established interruption" if missing == "service" else "Possible | Copper"
                        self.assertIn(expected, "\n".join(self.window.island.alerts.messages))
                report = self.window.changes.report
                self.assertIn("coverage changed", report)
                self.assertNotIn("No longer listed", report)
                self.assertIn("No changes in total", report)

    def test_changes_empty_partial_period_after_rollover(self):
        for period, start, end in (("sources_current", "8-2-30", "8-3-1"),
                                   ("sources_year", "8-12-30", "9-1-1")):
            with self.subTest(period=period):
                for tick, date in ((10, start), (11, end), (12, end), (13, end)):
                    d = island_snapshot()
                    d["game"].update(tick=tick, date=date, sessionId=period)
                    d[period] = {"products": {}}
                    if tick in (10, 12):
                        d[period]["products"]["Product_Copper"] = {
                            "produced": dict(rows=[dict(recipe="smelt", quantity=20)])}
                    if tick == 13:
                        del d[period]
                    self.capture_live(d)
                    report = self.window.changes.report
                    if tick in (11, 12):
                        self.assertIn("Continuing |", report)
                        self.assertNotIn("coverage changed", report)
                    if tick == 13:
                        self.assertIn("coverage changed", report)

    def test_changes_header_clicks_and_refresh(self):
        w = self.window
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(2)
        table = w.changes.products
        header = table.horizontalHeader()
        for tick in (11, 12):
            d = island_snapshot()
            d["game"]["tick"] = tick
            for i, values in enumerate(d["stats"]["products"].values()):
                values["quantity"] += (tick - 10) * (i - 3)
                values["stored"] += (tick - 10) * (10 - i)
            del d["stats"]["products"]["Product_Copper"]["stored"]
            self.capture_live(d)
            if tick == 12:
                self.assertEqual(header.sortIndicatorSection(), 6)
                self.assertEqual(header.sortIndicatorOrder(), order)
                self.assertEqual(table.item(table.rowCount() - 1, 6).text(), "unknown")
                break
            for col in range(7):
                point = QPoint(header.sectionViewportPosition(col) + 12, header.height() // 2)
                for _ in range(2):
                    QTest.mouseClick(header.viewport(), Qt.LeftButton, pos=point)
                    self.assertEqual(header.sortIndicatorSection(), col)
                    order = header.sortIndicatorOrder()
                    items = [table.item(row, col) for row in range(table.rowCount())]
                    values = [item.quantity if col else item.text() for item in items]
                    known = [v for v in values if v is not None]
                    self.assertEqual(values, sorted(known, reverse=order == Qt.DescendingOrder) +
                                     [None] * (len(values) - len(known)))
            w.copy.click()
            self.assertTrue(self.app.clipboard().text().splitlines()[-1].startswith("Copper |"))

    def test_changes_headers_and_scrollbar_gap(self):
        w = self.window
        self.capture_live(island_snapshot())
        d = island_snapshot()
        d["game"]["tick"] += 1
        for values in d["stats"]["products"].values():
            values["stored"] += 123
        self.capture_live(d)
        w.tabs.setCurrentIndex(2)
        table = w.changes.products
        table.setMaximumHeight(200)
        w.resize(600, 700)
        QTest.qWait(60)
        self.assertTrue(table.verticalScrollBar().isVisible())
        header = table.horizontalHeader()
        for column in range(table.columnCount()):
            title = table.horizontalHeaderItem(column).text()
            padding = 14 if column == table.columnCount() - 1 else 0
            self.assertGreaterEqual(table.columnWidth(column),
                                    header.fontMetrics().horizontalAdvance("▴  " + title) + 14 + padding)
        image = table.viewport().grab().toImage()
        height = int(table.rowHeight(0) * image.devicePixelRatio())
        right = max(x for x in range(image.width() - int(65 * image.devicePixelRatio()), image.width())
                    if any(image.pixelColor(x, y).lightness() > 120 for y in range(height)))
        self.assertGreaterEqual((image.width() - right) / image.devicePixelRatio(), 18)

    def test_changes_match_rule_despite_new_numbers(self):
        for tick, amount in [(10, 9), (11, 8)]:
            current = island_snapshot()
            current["game"]["tick"] = tick
            current["stats"]["products"]["Product_Electronics"]["quantity"] = amount
            self.capture_live(current)
        self.assertIn("Electronics", self.window.island.alerts.toPlainText())
        self.window.tabs.setCurrentIndex(2)
        self.window.copy.click()
        report = self.app.clipboard().text()
        self.assertIn("inspection findings appear in both captures", report)
        self.assertIn("Continuing | Calculated | Electronics total 8", report)
        self.assertNotIn("service recovery", report)
        self.assertNotIn("New |", self.window.changes.report)
        self.assertNotIn("No longer listed |", self.window.changes.report)

    def automatic_read(self, data):
        with patch("dashboard.capture", return_value=data) as collect:
            self.window.monitor.timer.timeout.emit()
            self.wait_for_live()
            collect.assert_called_once_with()

    def test_monitor_preserves_changes_scroll(self):
        w = self.window
        w.resize(1000, 550)
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(2)
        w.monitor.setCurrentIndex(1)

        def reading(tick):
            d = island_snapshot()
            d["game"].update(tick=tick, isPaused=True)
            for stats in d["stats"]["products"].values():
                stats["stored"] += tick
            return d

        self.automatic_read(reading(11))
        bars = [view.verticalScrollBar() for view in (w.changes.alerts, w.changes.products)]
        for bar in bars:
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(min(3, bar.maximum()))
        positions = [bar.value() for bar in bars]
        for tick in (11, 12):
            self.automatic_read(reading(tick))
            self.assertEqual([bar.value() for bar in bars], positions)
        w.tabs.setCurrentIndex(1)
        self.automatic_read(reading(13))
        self.automatic_read(reading(14))
        w.tabs.setCurrentIndex(2)
        self.app.processEvents()
        self.assertEqual([bar.value() for bar in bars], positions)

    def test_monitor_restores_reserve_cursor(self):
        w = self.window
        self.capture_live(snapshot())
        w.monitor.setCurrentIndex(1)
        QTest.mouseClick(w.reading, Qt.LeftButton)
        self.automatic_read(snapshot())
        self.assertTrue(w.reading.hasFocus())
        QTest.keyClicks(w.reading, "24")
        w.reading.setCursorPosition(1)
        QTest.qWait(3300)
        self.assertFalse(w.edit_guard.isActive())
        self.automatic_read(snapshot())
        self.assertTrue(w.reading.hasFocus())
        self.assertEqual(w.reading.cursorPosition(), 1)
        self.assertEqual(w.reading.text(), "24")
        w.reading.setSelection(0, 1)
        self.automatic_read(snapshot())
        self.assertEqual(w.reading.selectedText(), "2")
        QTest.keyClicks(self.app.focusWidget(), "3")
        self.assertEqual(w.report.reserve, 34)
        w.edit_guard.stop()
        advanced = snapshot()
        advanced["game"]["tick"] += 1
        self.automatic_read(advanced)
        self.assertIsNone(w.report.reserve)
        self.assertTrue(w.reading.hasFocus())
        QTest.keyClicks(self.app.focusWidget(), "7")
        self.assertEqual(w.report.reserve, 7)

    def test_monitor_timer_retry_and_f5(self):
        w = self.window
        self.assertTrue(w.monitor.isHidden())
        self.capture_live(island_snapshot())
        timer = w.monitor.timer
        self.assertFalse(timer.isActive())
        w.monitor.setCurrentIndex(1)
        self.assertTrue(timer.isActive())
        self.assertTrue(timer.isSingleShot())
        self.assertEqual(timer.interval(), 15000)
        previous = w.captured_at
        with patch("dashboard.capture", side_effect=OSError("offline")) as collect:
            timer.start(1)
            QTest.qWait(30)
            self.wait_for_live()
            collect.assert_called_once_with()
        self.assertEqual(w.captured_at, previous)
        self.assertTrue(w.error.isVisible())
        self.assertIn("RETRY", w.monitor_status.text())
        self.assertTrue(timer.isActive())
        self.assertEqual(timer.interval(), 15000)
        w.monitor.setCurrentIndex(2)
        with patch("dashboard.capture", return_value=island_snapshot()) as collect:
            w.refresh_key.activated.emit()
            self.assertFalse(timer.isActive())
            self.wait_for_live()
            collect.assert_called_once_with()
        self.assertTrue(w.error.isHidden())
        self.assertEqual(timer.interval(), 30000)
        self.assertTrue(timer.isActive())
        w.monitor.setCurrentIndex(0)
        self.assertFalse(timer.isActive())
        self.assertTrue(w.monitor_status.isHidden())

    def test_monitor_notices_are_dated_and_tick_aware(self):
        w = self.window
        self.capture_live(island_snapshot())
        w.tabs.setCurrentIndex(1)
        w.monitor.setCurrentIndex(3)
        self.assertEqual(w.monitor.timer.interval(), 60000)
        w.island.search.setText("Copper")
        w.island.search.setFocus()
        current = island_snapshot()
        current["game"].update(tick=11, isPaused=True, date="8-2-11")
        current["stats"]["products"]["Product_Copper"].update(quantity=0, stored=0)
        with patch("dashboard.capture", return_value=current):
            w.monitor.timer.timeout.emit()
            self.wait_for_live()
        self.assertTrue(w.island.search.hasFocus())
        self.assertEqual(w.tabs.currentIndex(), 1)
        self.assertTrue(w.notice.isVisible())
        self.assertIn("Feb 11, Year 8", w.notice.summary.text())
        self.assertIn("1 new", w.notice.summary.text())
        self.assertIn("1 no longer listed", w.notice.summary.text())
        w.notice.toggle.click()
        self.assertIn("Copper at zero", w.notice.details.toPlainText())
        self.assertIn("does not confirm", w.notice.details.toPlainText())
        self.assertNotIn("Continuing", w.notice.details.toPlainText())
        self.capture_live(current)
        self.assertTrue(w.notice.details.isVisible())
        w.notice.dismiss.click()
        self.capture_live(current)
        self.assertTrue(w.notice.isHidden())
        current["game"].update(tick=12, isPaused=False)
        self.capture_live(current)
        self.assertTrue(w.notice.isHidden())
        later = island_snapshot()
        later["game"].update(tick=13, date="8-2-12")
        self.capture_live(later)
        self.assertIn("Feb 12", w.notice.summary.text())
        self.assertFalse(w.notice.toggle.isChecked())
        later["game"].update(tick=14, date="8-2-13")
        self.capture_live(later)
        self.assertIn("Feb 12", w.notice.summary.text())
        later["game"]["sessionId"] = "restart"
        self.capture_live(later)
        self.assertTrue(w.notice.isHidden())

    def test_monitor_skips_unreliable_transitions_and_resets(self):
        w = self.window
        self.capture_live(island_snapshot())
        w.monitor.setCurrentIndex(1)
        for tick in (11, 12, 9):
            current = island_snapshot()
            current["game"]["tick"] = tick
            if tick == 11:
                del current["history_monthly"]["products"]["Product_Copper"]["dumped"]
            if tick != 12:
                current["stats"]["products"]["Product_Copper"].update(quantity=0, stored=0)
            self.capture_live(current)
            self.assertTrue(w.notice.isHidden())
        w.close()
        self.assertFalse(w.monitor.timer.isActive())
        self.assertFalse(w.clock.isActive())

    def test_monitor_waits_for_reserve_edits(self):
        w = self.window
        self.capture_live(snapshot())
        original = w.captured_at
        w.monitor.setCurrentIndex(1)
        w.reading.setText("2")
        with patch("dashboard.capture") as collect:
            w.monitor.timer.timeout.emit()
            collect.assert_not_called()
        self.assertEqual(w.monitor.timer.interval(), 3000)
        w.edit_guard.stop()
        with patch("dashboard.capture", return_value=snapshot()):
            w.monitor.timer.timeout.emit()
            w.reading.setText("23")
            self.wait_for_live()
        self.assertEqual(w.captured_at, original)
        self.assertEqual(w.report.reserve, 23)
        self.assertTrue(w.monitor.timer.isActive())
        self.assertEqual(w.monitor.timer.interval(), 15000)
        w.edit_guard.stop()
        w.plus.setDown(True)
        w.monitor.timer.timeout.emit()
        self.assertFalse(w.poll.isActive())
        w.plus.setDown(False)
        with patch("dashboard.capture", return_value=snapshot()):
            w.monitor.timer.timeout.emit()
            self.wait_for_live()
        self.assertGreater(w.captured_at, original)
        self.assertEqual(w.report.reserve, 23)

    def test_monitor_superseded_reads_never_overlap(self):
        from threading import Event
        w = self.window
        self.capture_live(island_snapshot())
        for action in ("off", "archive"):
            release = Event()
            original = w.captured_at
            def slow(*args):
                if args:
                    return coi.capture(*args)
                release.wait(3)
                return island_snapshot()

            with patch("dashboard.capture", side_effect=slow) as collect:
                w.monitor.setCurrentIndex(1)
                w.monitor.timer.timeout.emit()
                try:
                    self.assertTrue(w.poll.isActive())
                    w.monitor.setCurrentIndex(2)
                    w.refresh_key.activated.emit()
                    w.monitor.timer.timeout.emit()
                    self.assertFalse(w.monitor.timer.isActive())
                    if action == "off":
                        w.monitor.setCurrentIndex(0)
                    else:
                        w.load(self.path)
                finally:
                    release.set()
                self.wait_for_live()
                self.assertEqual(collect.call_count, 1 if action == "off" else 2)
            self.assertFalse(w.monitor.timer.isActive())
            self.assertEqual(w.captured_at, original if action == "off" else None)
        self.assertTrue(w.monitor.isHidden())
        self.capture_live(island_snapshot())
        self.assertFalse(w.monitor.timer.isActive())

    def test_live_refresh_identity_and_age(self):
        w = self.window
        current = snapshot()
        current["game"]["isPaused"] = True
        self.capture_live(current)
        self.assertIn("Refresh", w.live.text())
        self.assertTrue(any("Paused at capture" in x.text() for x in w.findChildren(QLabel)))
        header = next(x.text() for x in w.findChildren(QLabel) if "Paused at capture" in x.text())
        self.assertIn("Game date  Apr 1, Year 3", header)
        self.assertNotIn("Tick", header)
        self.assertNotIn("/", header)
        w.copy.click()
        self.assertIn("game date Apr 1, Year 3", self.app.clipboard().text())
        self.assertNotIn("tick", self.app.clipboard().text())
        with patch("dashboard.monotonic_ns", return_value=w.captured_at + 59_999_999_999):
            w.update_age()
            self.assertEqual(w.age.text(), "Captured 59s ago")
        with patch("dashboard.monotonic_ns", return_value=w.captured_at + 75_000_000_000):
            w.update_age()
            self.assertEqual(w.age.text(), "Captured 1m 15s ago")
        w.reading.setText("0")
        self.capture_live(snapshot())
        self.assertEqual(w.report.reserve, 0)
        for key, value in [("tick", 11), ("sessionId", "B"), ("gameId", "2")]:
            updated = snapshot()
            updated["game"] = dict(w.data["game"], **{key: value})
            w.reading.setText("35")
            self.capture_live(updated)
            self.assertIsNone(w.report.reserve)
        w.load(self.path)
        self.assertFalse(w.clock.isActive())
        w.reading.setText("44")
        self.capture_live(snapshot())
        self.assertIsNone(w.report.reserve)

    def test_f5_after_archive_queues_one_fresh_capture(self):
        from threading import Event
        release = Event()
        w = self.window
        calls = []

        def collect(*args):
            if args:
                return coi.capture(*args)
            calls.append(1)
            if len(calls) == 1:
                release.wait(3)
                raise OSError("superseded")
            fresh = snapshot()
            fresh["game"]["tick"] = 123
            return fresh

        with patch("dashboard.capture", side_effect=collect):
            w.live.click()
            try:
                w.load(self.path)
                self.assertTrue(w.live.isEnabled())
                w.refresh_key.activated.emit()
                w.refresh_key.activated.emit()
                self.assertIn("Queued", w.live.text())
                self.assertIsNone(w.captured_at)
            finally:
                release.set()
            self.wait_for_live()
        self.assertEqual(len(calls), 2)
        self.assertEqual(w.report.tick, 123)
        self.assertTrue(w.error.isHidden())

    def test_live_refresh_preserves_vertical_position(self):
        w = self.window
        w.resize(1050, 420)
        self.capture_live(snapshot())
        w.reading.setText("0")
        self.app.processEvents()
        bar = w.scroll.verticalScrollBar()
        self.assertGreater(bar.maximum(), 100)
        bar.setValue(95)
        self.capture_live(snapshot())
        self.assertEqual(bar.value(), 95)
        self.assertEqual(w.report.reserve, 0)

        advanced = snapshot()
        advanced["game"]["tick"] += 1
        self.capture_live(advanced)
        self.assertEqual(bar.value(), 95)
        self.assertIsNone(w.report.reserve)

        w.reading.setText("0")
        self.app.processEvents()
        bar.setValue(bar.maximum())
        before = bar.value()
        self.capture_live(advanced)
        self.assertEqual(bar.value(), before)

    def test_live_failure_preserves_view_and_allows_retry(self):
        w = self.window
        self.capture_live(snapshot())
        w.reading.setText("22")
        previous = w.captured_at
        with patch("dashboard.capture", side_effect=OSError("offline")):
            w.live.click()
            self.wait_for_live()
        self.assertIn("web_api_start", w.error.text())
        self.assertIn("Previous snapshot", w.error.text())
        self.assertEqual(w.captured_at, previous)
        self.assertEqual(w.report.reserve, 22)
        self.capture_live(snapshot())
        self.assertTrue(w.error.isHidden())

    def test_archive_wins_over_slow_live_result(self):
        from threading import Event
        release = Event()
        w = self.window

        def slow():
            release.wait(2)
            return snapshot()

        with patch("dashboard.capture", side_effect=lambda *args: coi.capture(*args) if args else slow()) as collect:
            w.live.click()
            try:
                self.assertFalse(w.live.isEnabled())
                w.request_live()
                w.load(self.path)
                w.reading.setText("19")
            finally:
                release.set()
            self.wait_for_live()
            self.assertEqual(collect.call_count, 2)
        self.assertIsNone(w.captured_at)
        self.assertEqual(w.report.reserve, 19)
        self.assertTrue(w.error.isHidden())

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
        for text in ("ARCHIVE", "Foundry Bay.zip", "Apr 1, Year 3", "Tick  10", "Mar Y3", "184"):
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
            for button in (w.copy, w.open_button, w.live):
                if button.isVisible():
                    self.assertGreaterEqual(button.width(), button.sizeHint().width(), button.text())
            for line in w.scroll.widget().findChildren(QLabel):
                if path is None or not line.wordWrap():
                    self.assertGreaterEqual(line.width(), line.sizeHint().width(), line.text())
                    self.assertGreaterEqual(line.height(), line.sizeHint().height(), line.text())

    def test_maintenance_history_matches_copy(self):
        w = self.window
        current = snapshot()
        current["history_monthly"]["products"]["Product_Electronics"]["consumedByMaintenance"] = (
            [3] * 6 + [0, 0, 0, 99])
        self.capture_live(current)
        self.assertIn("3 completed months", w.notes.text())
        labels = [x.text() for x in w.findChildren(QLabel)]
        for month in ("Jan Y3", "Feb Y3", "Mar Y3"):
            self.assertIn(month, labels)
        w.copy.click()
        self.assertIn("Electronics | 0 | 0 | 0", self.app.clipboard().text())
        self.assertIn("Mechanical parts | 12 | 6 | 0", self.app.clipboard().text())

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

    def test_drop_over_message_box(self):
        w = self.window
        w.tabs.setCurrentIndex(3)
        self.app.processEvents()
        prompt = w.assistant.prompt
        prompt.setPlainText("Keep this draft")
        self.assertFalse(prompt.acceptDrops())
        self.assertFalse(prompt.viewport().acceptDrops())
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.path))])
        pos = prompt.viewport().mapTo(w, prompt.viewport().rect().center())
        for kind in (QDragEnterEvent, QDropEvent):
            event = kind(pos, Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
            self.app.sendEvent(w, event)
            self.assertTrue(event.isAccepted())
        self.assertIsNotNone(w.report)
        self.assertEqual(w.tabs.currentIndex(), 3)
        self.assertEqual(prompt.toPlainText(), "Keep this draft")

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
