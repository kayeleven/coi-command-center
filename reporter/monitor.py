"""Session-only refresh controls and the most recent inspection changes."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QPushButton, QVBoxLayout

from island import Priorities, heading


class RefreshControl(QComboBox):
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Automatic live refresh")
        self.setToolTip("Refresh after each completed read. Opening a snapshot stops monitoring.")
        self.addItem("Auto refresh off", 0)
        for seconds in (15, 30, 60):
            self.addItem(f"Every {seconds} seconds", seconds)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)

    def wheelEvent(self, event):
        # Scrolling past the control should never start monitoring.
        event.ignore()


class Notice(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("notice")
        self.setStyleSheet("""
            QFrame#notice {background:#222b30; border-left:3px solid #ffbb54;}
            QPushButton {padding:4px 10px;}
            QTextEdit {background:#192127; border:none;}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 6, 10, 6)
        row = QHBoxLayout()
        self.summary = heading("", "amber")
        self.summary.setWordWrap(True)
        row.addWidget(self.summary, 1)
        self.toggle = QPushButton("Details")
        self.toggle.setCheckable(True)
        row.addWidget(self.toggle)
        self.dismiss = QPushButton("Dismiss")
        self.dismiss.clicked.connect(self.clear)
        row.addWidget(self.dismiss)
        layout.addLayout(row)
        self.details = Priorities()
        self.details.setAccessibleName("Latest inspection changes")
        self.details.setReadOnly(True)
        self.details.setAcceptDrops(False)
        self.details.setFixedHeight(116)
        self.details.hide()
        self.toggle.toggled.connect(self.details.setVisible)
        self.toggle.toggled.connect(lambda opened: self.toggle.setText("Hide details" if opened else "Details"))
        layout.addWidget(self.details)
        self.hide()

    def clear(self):
        self.hide()
        self.toggle.setChecked(False)
        self.summary.clear()
        self.details.set_findings([])

    def publish(self, date, delta):
        if not delta.new and not delta.removed:
            return
        counts = []
        if delta.new:
            counts.append(f"{len(delta.new)} new")
        if delta.removed:
            counts.append(f"{len(delta.removed)} no longer listed")
        self.summary.setText(f"Inspection changes   •   {date}   •   " + "   •   ".join(counts))
        self.details.set_findings(delta.changes())
        self.details.verticalScrollBar().setValue(0)
        self.show()
