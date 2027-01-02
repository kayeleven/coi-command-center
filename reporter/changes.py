"""In-memory comparisons between distinct live game ticks."""
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QHBoxLayout, QTableWidgetItem, QVBoxLayout, QWidget

from island_brief import comparison
from island import Inspections, Priorities, Quantity, heading, table
from maintenance import game_dates


@dataclass
class Reading:
    session: tuple
    tick: int
    date: str
    inventory: dict
    checks: Optional[Inspections]

    @property
    def day(self):
        year, month, day = map(int, self.date.split("-"))
        return (year * 12 + month) * 30 + day


def difference(before, now):
    if before is not None and now is not None:
        return now - before


def inventory_changes(before, now):
    rows = []
    for key in before.keys() | now.keys():
        old_name, old_total, old_stored = before.get(key, (key, None, None))
        name, total, stored = now.get(key, (old_name, None, None))
        delta = difference(old_total, total)
        stored_delta = difference(old_stored, stored)
        if delta != 0 or stored_delta != 0:
            rows.append((name, old_total, total, delta, old_stored, stored, stored_delta))
    # Largest total losses first, incomplete totals last.
    return sorted(rows, key=lambda row: (row[3] is None, row[3], row[0].casefold()))


@dataclass
class InspectionDelta:
    new: list
    removed: list
    continuing: list
    unavailable: str = ""

    def changes(self):
        lines = [f"New | {text}" for text in self.new]
        if self.removed:
            lines.extend(f"No longer listed | {text}" for text in self.removed)
            lines.append("A finding leaving the list does not confirm service recovery.")
        return lines

    def messages(self):
        if self.unavailable:
            return [self.unavailable]
        lines = self.changes()
        if self.continuing:
            count = len(self.continuing)
            subject = "1 inspection finding appears" if count == 1 else f"{count} inspection findings appear"
            lines.append(f"{subject} in both captures. Current details follow.")
            lines.extend(f"Continuing | {text}" for text in self.continuing)
        return lines or ["No inspection findings in either capture."]


def transitions(before, now):
    if before.checks is None or now.checks is None or before.inventory.keys() != now.inventory.keys():
        return InspectionDelta([], [], [], "Inspection lists cannot be compared. Product coverage changed or checks were unavailable.")
    if (before.checks.services != now.checks.services or
            before.checks.source_periods != now.checks.source_periods):
        return InspectionDelta([], [], [], "Inspection lists cannot be compared. Service history or process source coverage changed.")
    prior, current = before.checks.messages, now.checks.messages
    return InspectionDelta(
        [text for key, text in current.items() if key not in prior],
        [text for key, text in prior.items() if key not in current],
        [text for key, text in current.items() if key in prior],
    )


COLUMNS = ["Product", "Prior total", "Total now", "Δ total", "Prior stored", "Stored now", "Δ stored"]


class Changes(QWidget):
    def __init__(self):
        super().__init__()
        self.previous = self.latest = None
        self.baseline = "No earlier distinct live tick available."
        self.pending_positions = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        meta = QHBoxLayout()
        self.source = heading("", "muted")
        self.age = heading("", "muted")
        meta.addWidget(self.source, 1)
        meta.addWidget(self.age)
        layout.addLayout(meta)
        self.interval = heading("")
        layout.addWidget(self.interval)
        self.alerts = Priorities()
        self.alerts.setReadOnly(True)
        self.summary = heading("", "muted")
        self.products = table(COLUMNS)
        self.products.horizontalHeader().setSectionResizeMode(0, QHeaderView.Interactive)
        self.products.setAccessibleName("Inventory changes")
        self.products.setWordWrap(False)
        self.alerts.setAccessibleName("Inspection changes")
        self.alerts.setAcceptDrops(False)
        self.source.setWordWrap(True)
        self.products.setColumnWidth(0, 200)
        header = self.products.horizontalHeader()
        header.end_padding = 14
        header.setSectionsClickable(True)
        self.products.setSortingEnabled(True)
        self.products.sortItems(3, Qt.AscendingOrder)
        self.setMinimumWidth(890)
        layout.addWidget(self.alerts, 1)
        layout.addWidget(self.summary)
        layout.addWidget(self.products, 2)
        self.spacer = QWidget()
        layout.addWidget(self.spacer, 1)

    def showEvent(self, event):
        super().showEvent(event)
        # Measure after the dashboard stylesheet has set the header font.
        header = self.products.horizontalHeader()
        width = max(header.fontMetrics().horizontalAdvance("▴  " + title) +
                    (header.end_padding if title == COLUMNS[-1] else 0) for title in COLUMNS[1:])
        section = width + 16  # Header text margins
        header.setMinimumSectionSize(section)
        # Leave room for the frame and a vertical scrollbar.
        minimum = max(200, section) + (len(COLUMNS) - 1) * section + 36
        self.setMinimumWidth(max(890, minimum))
        if self.pending_positions is not None:
            self.restore_positions(self.pending_positions)
            self.pending_positions = None

    def restore_positions(self, positions):
        self.products.doItemsLayout()
        self.alerts.verticalScrollBar().setValue(positions[0])
        self.products.verticalScrollBar().setValue(positions[1])

    @property
    def report(self):
        lines = self.report_lines.copy()
        for row in range(self.products.rowCount()):
            lines.append(" | ".join(self.products.item(row, col).text() for col in range(len(COLUMNS))))
        return "\n".join(lines)

    def advance(self, game, inventory, checks):
        session = (game.get("gameId"), game.get("sessionId"))
        tick = game.get("tick")
        if any(value in (None, "") for value in session) or not isinstance(tick, int):
            self.previous = self.latest = None
            return "Missing session or tick. Live comparison unavailable."
        current = Reading(session, tick, game["date"], inventory, checks)
        last = self.latest
        self.latest = current
        if last is None:
            return "Baseline recorded. Refresh after game time advances."
        if session != last.session or tick < last.tick or current.day < last.day or (
                tick == last.tick and current.day != last.day):
            self.previous = None
            return "Session or timeline changed. New baseline recorded."
        if tick > last.tick:
            self.previous = last
        if self.previous is None:
            return "Same game tick. Refresh after game time advances."

    def populate(self, game, source, inventory, checks):
        positions = self.pending_positions or (self.alerts.verticalScrollBar().value(),
                                               self.products.verticalScrollBar().value())
        self.source.setText(source)
        self.age.clear()
        last = self.latest
        status = (self.advance(game, inventory, checks) if game is not None else
                  "Archives are excluded from live comparisons. Press F5 to resume.")
        for widget in (self.alerts, self.summary, self.products):
            widget.setVisible(status is None)
        self.spacer.setVisible(status is not None)
        self.products.setRowCount(0)
        if status:
            if game is None:
                self.brief_lines = ("Archive. No live comparison.",)
            else:
                # A repeat of the baseline tick changes the refresh hint only.
                if not (last and self.latest and last.session == self.latest.session
                        and last.tick == self.latest.tick and last.date == self.latest.date):
                    self.baseline = status
                self.brief_lines = (self.baseline,)
            self.pending_positions = None
            self.alerts.clear()
            self.interval.setText(status)
            self.report_lines = [source, status]
            return

        before, now = self.previous, self.latest
        days = now.day - before.day
        elapsed = f"{days} game day{'s' if days != 1 else ''}" if days else "same game day"
        interval = f"Since {game_dates(before.date)[0]}   •   {elapsed}"
        self.interval.setText(interval)
        delta = transitions(before, now)
        messages = delta.messages()
        self.alerts.set_findings(messages)
        rows = inventory_changes(before.inventory, now.inventory)
        self.brief_lines = comparison(before, rows, delta)
        summary = ("Changed or incomplete inventory   •   Change since the previous live capture"
                   if rows else "No changes in total or stored inventory.")
        self.summary.setText(summary)
        lines = [source, interval, *messages, summary]
        if rows:
            lines.append(" | ".join(COLUMNS))
        self.products.setSortingEnabled(False)
        self.products.setRowCount(len(rows))
        for row, (name, *values) in enumerate(rows):
            item = QTableWidgetItem(name)
            item.setToolTip(name)
            self.products.setItem(row, 0, item)
            for column, value in enumerate(values, 1):
                self.products.setItem(row, column, Quantity(value))
        self.products.setSortingEnabled(True)
        # A hidden table may have no scroll range until Qt lays it out again.
        self.pending_positions = positions if not self.isVisible() else None
        self.restore_positions(positions)
        self.report_lines = lines
        # A repeated tick still displays its comparison but cannot raise a fresh notice.
        if before is last:
            return delta
