"""Native offline Command Center. Launch with Command Center.cmd."""
import math
import sys
import zipfile
from pathlib import Path

from PySide6.QtCore import Qt, QRectF, QRegularExpression, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QFont, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QApplication, QLineEdit, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from coi import capture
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
QLabel#error { color:#ffad97; }
QPushButton, QLineEdit { background:#253039; border:1px solid #43515c;
    border-radius:6px; padding:8px 14px; font-weight:600; }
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
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        header = QHBoxLayout()
        header.addWidget(label("///   COI", "amber"))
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
        header.addWidget(self.open_button)
        root.addLayout(header)
        self.error = label("", "error", True)
        self.error.hide()
        root.addWidget(self.error)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        root.addWidget(self.scroll)
        self.welcome()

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
            ("ARCHIVE   /   OFFLINE", "amber"),
            ("Investigate maintenance", "title"),
            ("Drop an Island Reports ZIP here or select Open snapshot.", ""),
            ("Review inventory, monthly use and reserve observations without starting the game.", "muted"),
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
        margins = self.layout().contentsMargins()
        self.setMinimumWidth(page.minimumSizeHint().width() + margins.left() + margins.right()
                             + self.scroll.verticalScrollBar().sizeHint().width())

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

    def load(self, path):
        # Build a replacement before changing the visible capture or its observation.
        try:
            data = capture(path)
            report = analyze(data)
            replacement = self.build_page(path.name, report)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, zipfile.BadZipFile) as exc:
            suffix = " Previous snapshot still displayed." if self.data is not None else ""
            self.error.setText(f"Could not open {path.name}: {exc}.{suffix} Choose another snapshot.")
            self.error.show()
            return
        self.error.hide()
        page, self.reading, self.dial, self.notes, self.minus, self.plus = replacement
        self.data = data
        self.set_page(page)
        self.copy.show()
        self.refresh()

    def build_page(self, filename, report):
        page = QWidget()
        page.setObjectName("page")
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 16, 0, 4)
        column.setSpacing(14)
        column.addWidget(label("Maintenance", "title"))
        column.addWidget(label(f"ARCHIVE    /    {filename}      •      Game date  {report.date}"
                               f"      •      Tick  {report.tick:,}", "amber", True))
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
        reserve.addLayout(prompt)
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
        reserve.addLayout(controls)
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
        grid.addWidget(label(f"Complete month   /   {report.period}", "muted"), 0, 4, 1, 3, Qt.AlignRight)
        for i, name in enumerate(["Material", "Stored share", "Total", "Stored", "Made", "Used", "Maint."]):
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
            for i, number in enumerate([item.total, item.stored, item.produced,
                                        item.consumed, item.maintenance], 2):
                grid.addWidget(label(show(number), "value"), row * 2 + 1, i, Qt.AlignRight)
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
        return page, reading, dial, notes, minus, plus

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

    def copy_report(self):
        QApplication.clipboard().setText(render(self.report))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Dashboard()
    if len(sys.argv) > 1:
        window.load(Path(sys.argv[1]))
    window.show()
    sys.exit(app.exec())
