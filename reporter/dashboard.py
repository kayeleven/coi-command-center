"""Native Command Center. Launch with Command Center.cmd."""
import math
import sys
import zipfile
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from time import monotonic_ns

from PySide6.QtCore import Qt, QRectF, QRegularExpression, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QFont, QRegularExpressionValidator, QShortcut
from PySide6.QtWidgets import (
    QApplication, QLineEdit, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QProgressBar, QPushButton, QScrollArea, QTabBar, QVBoxLayout, QWidget,
)

from assistant_panel import Assistant
from coi import capture
from changes import Changes
from island import Island
from island_brief import summarize
from monitor import Notice, RefreshControl
from maintenance import ACCESS, LIMIT, analyze, render, show

STYLE = """
QWidget { color:#ecf1f4; font:15px "Segoe UI"; }
QWidget#window, QScrollArea, QWidget#page { background:#101519; border:none; }
QFrame#card { background:#1a2127; border:1px solid #303b43; border-radius:10px; }
QLabel#brand { font-size:19px; font-weight:700; }
QLabel#title { font-size:30px; font-weight:700; }
QLabel#amber { color:#ffbb54; font-size:13px; font-weight:700; }
QLabel#muted { color:#aebdc8; font-size:14px; }
QLabel#value { font: 16px "Consolas"; }
QLabel#live { color:#62cbbb; font-size:13px; font-weight:700; }
QTabBar::tab { color:#aebdc8; padding:8px 20px; border-bottom:2px solid #344049; }
QTabBar::tab:selected { color:#ffbb54; border-bottom:2px solid #ffbb54; }
QLabel#error { color:#ffad97; }
QPushButton, QLineEdit { background:#253039; border:1px solid #43515c;
    border-radius:6px; padding:8px 14px; font-weight:600; }
QComboBox { background:#253039; border:1px solid #43515c; padding:5px 9px; border-radius:5px; }
QComboBox:focus { border-color:#819ca8; }
QComboBox QAbstractItemView { background:#192127; selection-background-color:#28534f; }
QPushButton:hover { background:#33404c; }
QPushButton#open { background:#ffbb54; color:#171b1f; border:none; padding:10px 20px; }
QPushButton#open:hover { background:#ffd08a; }
QPushButton:focus, QLineEdit:focus { border:1px solid #fff; }
QLineEdit { padding:8px 4px; background:#101519; border-color:#647888; }
QPushButton#step { padding:0; font-size:20px; }
QPushButton:disabled { color:#75848e; }
QPushButton#reset { padding:3px 8px; font-size:13px; }
QProgressBar { background:#35414b; border:none; border-radius:3px; }
QProgressBar::chunk { background:#62cbbb; border-radius:3px; }
QFrame#drop { background:#161e24; border:2px dashed #43515c; border-radius:12px; }
QFrame#rule { background:#344049; max-height:1px; min-height:1px; }
"""


def label(text, role="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(role)
    widget.setWordWrap(wrap)
    return widget


def card():
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(22, 19, 22, 19)
    layout.setSpacing(14)
    return frame, layout


class ReserveField(QLineEdit):
    stepped = Signal(int)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(False)  # Let the dashboard handle ZIPs over the field too.
        self.remainder = 0

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if not delta:
            event.ignore()
            return
        event.accept()
        # High-resolution wheels can send fractions of a 120-unit notch.
        self.remainder += delta
        steps = math.trunc(self.remainder / 120)
        if steps:
            self.remainder -= steps * 120
            self.stepped.emit(steps)

    def leaveEvent(self, event):
        self.remainder = 0
        super().leaveEvent(event)


class ReserveDial(QWidget):
    def __init__(self):
        super().__init__()
        self.reading = None
        self.setFixedSize(188, 156)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(16, 10, 156, 156)
        painter.setPen(QPen(QColor("#35414b"), 12))
        painter.drawArc(rect, 215 * 16, -250 * 16)
        value = self.reading
        color = "#aebdc8" if value is None else "#ff9074" if value == 0 else "#ffbb54"
        if value is not None:
            painter.setPen(QPen(QColor(color), 12))
            painter.drawArc(rect, 215 * 16, -round(value * 40))
        painter.setPen(QColor(color))
        font = QFont("Segoe UI")
        font.setBold(True)
        font.setPixelSize(23 if value is None else 30)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignCenter, "Unknown" if value is None else f"{value:g}%")
        painter.end()


def collect_live(results):
    """Keep the worker independent of Qt, including when the window closes."""
    try:
        results.put((capture(), monotonic_ns(), None))
    except Exception as exc:
        results.put((None, None, str(exc) or type(exc).__name__))


def same_capture(previous, current):
    return all(current.get(key) is not None and previous.get(key) == current[key]
               for key in ("gameId", "sessionId", "date", "tick"))


class Dashboard(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("window")
        self.setWindowTitle("COI Command Center")
        self.setStyleSheet(STYLE)
        self.resize(1090, 780)
        self.setAcceptDrops(True)
        self.data = None
        self.report = None
        self.captured_at = None
        self.results = SimpleQueue()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.finish_live)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.update_age)
        self.discard_pending = False
        self.live_queued = False
        self.automatic = False
        self.edit_guard = QTimer(self)
        self.edit_guard.setSingleShot(True)
        self.edit_guard.setInterval(3000)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        header = QHBoxLayout()
        header.addWidget(label("COI", "amber"))
        header.addWidget(label("Command Center", "brand"))
        header.addStretch()
        self.copy = QPushButton("Copy report")
        self.copy.clicked.connect(self.copy_report)
        self.copy.hide()
        header.addWidget(self.copy)
        self.open_button = QPushButton("Open snapshot…")
        self.open_button.setObjectName("open")
        self.open_button.setShortcut("Ctrl+O")
        self.open_button.clicked.connect(self.choose)
        self.live = QPushButton("Capture live")
        self.refresh_key = QShortcut("F5", self)
        self.refresh_key.activated.connect(self.request_live)
        self.live.setToolTip("Read the running game once (F5)")
        self.live.clicked.connect(self.request_live)
        header.addWidget(self.live)
        header.addWidget(self.open_button)
        root.addLayout(header)
        self.error = label("", "error", True)
        self.error.hide()
        root.addWidget(self.error)
        self.tabs = QTabBar()
        self.tabs.addTab("Start")
        self.tabs.addTab("Island")
        self.tabs.addTab("Changes")
        self.tabs.setExpanding(False)
        self.tabs.addTab("Assistant")
        self.tabs.setTabVisible(1, False)
        self.tabs.setTabVisible(2, False)
        navigation = QHBoxLayout()
        navigation.addWidget(self.tabs)
        navigation.addStretch()
        self.monitor_status = label("", "live")
        self.monitor_status.hide()
        navigation.addWidget(self.monitor_status)
        self.monitor = RefreshControl()
        self.monitor.hide()
        self.monitor.currentIndexChanged.connect(self.change_interval)
        self.monitor.timer.timeout.connect(self.auto_refresh)
        navigation.addWidget(self.monitor)
        root.addLayout(navigation)
        self.notice = Notice()
        root.addWidget(self.notice)
        self.island = Island()
        self.island.setMinimumWidth(890)
        self.island.hide()
        root.addWidget(self.island)
        self.changes = Changes()
        self.changes.setStyleSheet(self.island.styleSheet())
        self.changes.hide()
        root.addWidget(self.changes)
        self.assistant = Assistant()
        self.assistant.hide()
        root.addWidget(self.assistant)
        self.tabs.currentChanged.connect(self.switch_view)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        root.addWidget(self.scroll)
        self.welcome()

    def switch_view(self, index):
        # Hide the outgoing page first so Qt never sizes the window for two pages.
        pages = (self.scroll, self.island, self.changes, self.assistant)
        for page in pages:
            if page is not pages[index]:
                page.hide()
        pages[index].show()
        self.copy.setVisible(index != 3 and self.data is not None)
        if index == 3:
            return
        self.copy.setToolTip(("Copy the Maintenance investigation",
                              "Copy the capture label and Island inspection priorities",
                              "Copy the live comparison")[index])

    def welcome(self):
        page = QWidget()
        page.setObjectName("page")
        column = QVBoxLayout(page)
        column.addStretch()
        frame, drop = card()
        frame.setObjectName("drop")
        drop.setContentsMargins(24, 58, 24, 58)
        column.addWidget(frame)
        for text, role in [
            ("LIVE   •   ARCHIVE", "amber"),
            ("Inspect your island", "title"),
            ("Drop an Island Reports ZIP here or choose Capture live (F5).", ""),
            ("For live capture, run web_api_start in the game console.", "muted"),
        ]:
            line = label(text, role)
            line.setAlignment(Qt.AlignCenter)
            drop.addWidget(line)
        column.addStretch()
        self.set_page(page)

    def set_page(self, page):
        self.scroll.setWidget(page)
        page.ensurePolished()
        # Leave room for the vertical scrollbar even when the window is short.
        # Constrain the page only. Qt sizes the window for the wider of page and header.
        self.scroll.setMinimumWidth(page.minimumSizeHint().width()
                                    + self.scroll.verticalScrollBar().sizeHint().width())
        self.layout().activate()

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Open snapshot", "", "Island Reports (*.zip)")
        if name:
            self.load(Path(name))

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.load(Path(event.mimeData().urls()[0].toLocalFile()))
        event.acceptProposedAction()

    def change_interval(self):
        if not self.monitor.currentData():
            self.notice.clear()
            if self.poll.isActive() and self.automatic:
                self.discard_pending = True
        self.schedule_refresh()

    def schedule_refresh(self):
        timer = self.monitor.timer
        timer.stop()
        seconds = self.monitor.currentData()
        active = bool(seconds and self.captured_at is not None)
        self.monitor_status.setVisible(active)
        if active and not self.poll.isActive():
            self.monitor_status.setText("RETRY SCHEDULED" if not self.error.isHidden() else "MONITORING")
            timer.start(seconds * 1000)

    def editing_reserve(self):
        return self.edit_guard.isActive() or self.minus.isDown() or self.plus.isDown()

    def auto_refresh(self):
        if not self.monitor.currentData() or self.captured_at is None or self.poll.isActive():
            return
        if self.editing_reserve():
            self.monitor_status.setText("EDITING RESERVE")
            self.monitor.timer.start(3000)
            return
        self.request_live(automatic=True)

    def closeEvent(self, event):
        self.assistant.shutdown()
        self.monitor.setCurrentIndex(0)
        self.clock.stop()
        self.edit_guard.stop()
        self.poll.stop()
        self.live_queued = False
        self.discard_pending = True
        super().closeEvent(event)

    def request_live(self, *, automatic=False):
        if self.poll.isActive():
            if self.discard_pending:
                self.live_queued = True
                self.live.setEnabled(False)
                self.live.setText("Queued…")
            return
        self.monitor.timer.stop()
        self.automatic = automatic
        self.monitor_status.setText("READING")
        self.live.setEnabled(False)
        self.live.setText("Capturing…")
        self.discard_pending = False
        Thread(target=collect_live, args=(self.results,), daemon=True).start()
        self.poll.start(50)

    def finish_live(self):
        try:
            data, captured_at, error = self.results.get_nowait()
        except Empty:
            return
        self.poll.stop()
        if self.live_queued:
            self.live_queued = False
            self.request_live()
            return
        self.live.setEnabled(True)
        # An edit can start after the background request has already left.
        if not self.discard_pending and self.automatic and error is None and self.editing_reserve():
            self.discard_pending = True
        if not self.discard_pending:
            if error is None:
                try:
                    self.display_capture(data, captured_at=captured_at)
                except (ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
                    error = str(exc)
            if error is not None:
                self.show_failure(f"Live capture failed: {error}. Check web_api_start in the game "
                                  "console, pause the game and retry with F5.")
        self.live.setText("Refresh live" if self.captured_at is not None else "Capture live")
        self.schedule_refresh()

    def update_age(self):
        seconds = max(0, (monotonic_ns() - self.captured_at) // 1_000_000_000)
        age = f"{seconds}s" if seconds < 60 else f"{seconds // 60}m {seconds % 60:02d}s"
        self.age.setText(f"Captured {age} ago")
        self.island.age.setText(self.age.text())
        self.changes.age.setText(self.age.text())

    def show_failure(self, message):
        if self.data is not None:
            message += " Previous snapshot still displayed."
        self.error.setText(message)
        self.error.show()

    def load(self, path):
        self.monitor.setCurrentIndex(0)
        # Selecting an archive supersedes any pending request, even if the ZIP fails.
        self.discard_pending = True
        self.live_queued = False
        try:
            self.display_capture(capture(path), filename=path.name)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, zipfile.BadZipFile) as exc:
            self.show_failure(f"Could not open {path.name}: {exc}. Choose another snapshot.")
        self.live.setEnabled(True)
        self.live.setText("Capture live" if self.captured_at is None else "Refresh live")

    def display_capture(self, data, filename=None, captured_at=None):
        game = data["game"]
        live = captured_at is not None
        source = "LIVE" if live else f"ARCHIVE    •    {filename}"
        if live and isinstance(game.get("isPaused"), bool):
            source += "    •    Paused at capture" if game["isPaused"] else "    •    Running at capture"
        refreshing = live and self.captured_at is not None
        position = self.scroll.verticalScrollBar().value() if refreshing else 0
        keep = refreshing and same_capture(self.data["game"], game)
        previous = self.reading.text() if keep else ""
        restore_focus = refreshing and self.focusWidget() is self.reading
        if restore_focus and keep:
            cursor = self.reading.cursorPosition()
            anchor = self.reading.selectionStart()
            if anchor == cursor:
                anchor = self.reading.selectionEnd()
        report = analyze(data)
        heading = f"{source}    •    Game date  {report.date}"
        if not live:
            heading += f"    •    Tick  {report.tick:,}"
        replacement = self.build_page(heading, report, live)
        inventory, checks = self.island.populate(data, heading, refreshing)
        delta = self.changes.populate(game if live else None, heading, inventory, checks)
        self.monitor.setVisible(live)
        if not live or self.changes.previous is None:
            self.notice.clear()
        elif self.monitor.currentData() and delta is not None:
            self.notice.publish(report.date, delta)
        self.island.age.clear()
        self.clock.stop()
        self.error.hide()
        page, self.reading, self.dial, self.notes, self.minus, self.plus, self.age = replacement
        self.data = data
        self.captured_at = captured_at
        if live:
            self.update_age()
            self.clock.start(1000)
        if previous:
            self.reading.setText(previous)
        else:
            self.refresh()
        summary = summarize(self.report, live, game.get("isPaused"), inventory, self.island.monthly,
                            self.island.alerts.messages, self.changes.brief_lines)
        self.assistant.set_capture(game, live)
        self.assistant.evidence.capture(summary, keep)
        self.reading.textChanged.connect(self.update_observation)
        self.edit_guard.stop()
        if live:
            self.reading.textChanged.connect(lambda: self.edit_guard.start())
        # Populate the notes before Qt measures the replacement page and its scroll range.
        self.set_page(page)
        self.tabs.setTabText(0, "Maintenance")
        self.tabs.setTabVisible(1, True)
        self.tabs.setTabVisible(2, True)
        self.switch_view(self.tabs.currentIndex())
        if restore_focus:
            self.reading.setFocus(Qt.OtherFocusReason)
            if keep:
                if anchor < 0:
                    self.reading.setCursorPosition(cursor)
                else:
                    self.reading.setSelection(anchor, cursor - anchor)
        self.scroll.verticalScrollBar().setValue(position)

    def build_page(self, heading, report, live):
        page = QWidget()
        page.setObjectName("page")
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 16, 0, 4)
        column.setSpacing(14)
        metadata = QHBoxLayout()
        metadata.addWidget(label(heading, "live" if live else "amber", True), 1)
        age = label("", "muted") if live else None
        if live:
            metadata.addWidget(age)
        column.addLayout(metadata)
        body = QHBoxLayout()
        body.setSpacing(16)
        column.addLayout(body)
        reserve_frame, reserve = card()
        body.addWidget(reserve_frame)
        reserve.addWidget(label("MAINTENANCE RESERVE", "amber"))
        dial = ReserveDial()
        reserve.setContentsMargins(36, 19, 36, 19)
        reserve.addWidget(dial, 0, Qt.AlignHCenter)
        prompt = QHBoxLayout()
        prompt.addWidget(label("Enter reserve (%)"))
        clear = QPushButton("Reset")
        clear.setObjectName("reset")
        prompt.addWidget(clear)
        entry = QVBoxLayout()
        entry.setSpacing(5)
        entry.addLayout(prompt)
        controls = QHBoxLayout()
        reading = ReserveField()
        reading.stepped.connect(self.adjust_reserve)
        reading.setToolTip("Scroll to adjust by 1%. Hold − or + to move in 5% steps.")
        reading.setAccessibleName("Observed reserve percent")
        reading.setPlaceholderText("0–100")
        reading.setAlignment(Qt.AlignCenter)
        pattern = QRegularExpression(r"(?:100(?:[.,]0{0,2})?|[0-9]{1,2}(?:[.,][0-9]{0,2})?)")
        reading.setValidator(QRegularExpressionValidator(pattern, reading))
        reading.textChanged.connect(self.refresh)
        clear.clicked.connect(reading.clear)
        minus = self.step_button("−", "Decrease reserve", -1)
        plus = self.step_button("+", "Increase reserve", 1)
        controls.addWidget(minus)
        controls.addWidget(reading, 1)
        controls.addWidget(plus)
        entry.addLayout(controls)
        reserve.addLayout(entry)
        reserve.addWidget(label("Optional reading at capture. Leave blank if unknown.", "muted", True))
        reserve.addStretch()
        supply_frame, supply = card()
        body.addWidget(supply_frame, 1)
        supply.addWidget(label("MATERIAL FLOW", "amber"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(11)
        grid.setColumnStretch(1, 1)
        supply.addLayout(grid)
        grid.addWidget(label("At capture", "muted"), 0, 1, 1, 3, Qt.AlignRight)
        grid.addWidget(label(f"Complete month   •   {report.period}", "muted"), 0, 4, 1, 3, Qt.AlignRight)
        for i, name in enumerate(["Material", "Stored share", "Stored", "Total", "Made", "Used", "Maint."]):
            grid.addWidget(label(name, "muted"), 1, i, Qt.AlignRight if i > 1 else Qt.AlignLeft)
        for row, item in enumerate((*report.inputs, report.copper), 1):
            rule = QFrame()
            rule.setObjectName("rule")
            grid.addWidget(rule, row * 2, 0, 1, 7)
            grid.addWidget(label(item.name), row * 2 + 1, 0)
            if item.total and item.stored is not None and 0 <= item.stored <= item.total:
                share = QProgressBar()
                share.setFixedHeight(7)
                share.setAccessibleName(f"{item.name} stored share")
                share.setTextVisible(False)
                share.setValue(round(100 * item.stored / item.total))
                share.setToolTip(f"{item.stored / item.total:.1%} of island total in storage")
            else:
                share = label("—", "muted")
            grid.addWidget(share, row * 2 + 1, 1)
            for i, number in enumerate([item.stored, item.total, item.produced,
                                        item.consumed, item.maintenance], 2):
                grid.addWidget(label(show(number), "value"), row * 2 + 1, i, Qt.AlignRight)
        divider = QFrame()
        divider.setObjectName("rule")
        supply.addWidget(divider)
        history = QGridLayout()
        history.setColumnStretch(0, 1)
        history.setHorizontalSpacing(24)
        history.setVerticalSpacing(6)
        history.addWidget(label("MAINTENANCE USE", "amber"), 0, 0)
        for col, month in enumerate(report.months, 1):
            history.addWidget(label(month, "muted"), 0, col, Qt.AlignRight)
        for row, item in enumerate(report.inputs, 1):
            history.addWidget(label(item.name), row, 0)
            for col, value in enumerate(report.history_values(item), 1):
                history.addWidget(label(value, "value"), row, col, Qt.AlignRight)
        supply.addLayout(history)
        supply.addStretch()
        supply.addWidget(label("Maint. shows the portion used for maintenance. " + ACCESS, "muted", True))
        checks_frame, checks = card()
        column.addWidget(checks_frame)
        checks.addWidget(label("INSPECTION NOTES", "amber"))
        notes = label("", "", True)
        notes.setTextInteractionFlags(Qt.TextSelectableByMouse)
        checks.addWidget(notes)
        checks.addWidget(label(LIMIT, "muted", True))
        column.addStretch()
        return page, reading, dial, notes, minus, plus, age

    def step_button(self, symbol, description, delta):
        button = QPushButton(symbol)
        button.setObjectName("step")
        button.setAccessibleName(description)
        button.setFixedSize(40, 40)
        timer = QTimer(button)
        timer.setSingleShot(True)
        held = False

        def start():
            nonlocal held
            held = False
            timer.start(400)

        def repeat():
            nonlocal held
            if not button.isDown() or not button.isEnabled():
                timer.stop()
                return
            held = True
            current = self.report.reserve
            if current is None:
                self.adjust_reserve(delta)
            else:
                # Jump to the next multiple even after typing a fractional reading.
                level = math.floor(current / 5) if delta > 0 else math.ceil(current / 5)
                self.reading.setText(str((level + delta) * 5))
            if button.isEnabled():
                timer.start(150)

        timer.timeout.connect(repeat)
        button.pressed.connect(start)
        button.released.connect(timer.stop)
        button.clicked.connect(lambda: None if held else self.adjust_reserve(delta))
        return button

    def adjust_reserve(self, delta):
        current = self.report.reserve
        if current is None and delta < 0:
            return
        value = min(100, delta - 1) if current is None else min(100, max(0, current + delta))
        self.reading.setText(f"{value:g}")

    def refresh(self):
        text = self.reading.text().replace(",", ".")
        value = float(text) if text else None
        self.minus.setEnabled(value is not None and value > 0)
        self.plus.setEnabled(value is None or value < 100)
        self.report = analyze(self.data, value)
        self.dial.reading = self.report.reserve
        self.dial.update()
        self.notes.setText("\n".join(f"•   {line}" for line in self.report.guidance) or "No additional checks suggested for this reading.")

    def update_observation(self):
        self.assistant.evidence.observe(self.report.reserve)

    def copy_report(self):
        if self.tabs.currentIndex() == 2:
            text = self.changes.report
        elif self.tabs.currentIndex() == 1:
            text = self.island.capture_label + "\n" + "\n".join(self.island.alerts.messages)
        else:
            text = render(self.report, live=self.captured_at is not None)
        QApplication.clipboard().setText(text)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Dashboard()
    if len(sys.argv) > 1:
        window.load(Path(sys.argv[1]))
    window.show()
    sys.exit(app.exec())
