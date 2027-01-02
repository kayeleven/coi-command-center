"""Session-local selection and inspection of immutable dashboard evidence."""
from dataclasses import replace

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from investigation import attach_lookup
from island_brief import Brief


class BriefPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.sequence = 0
        self.pin_on_current_capture = False
        self.edit_timer = QTimer(self)
        self.edit_timer.setSingleShot(True)
        self.edit_timer.timeout.connect(self.commit_observation)
        self.latest = self.pinned = None
        self.attachments = {}
        self.lookups = {}
        self.pending_lookup = None
        self.busy = False
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        self.label.setObjectName("muted")
        row.addWidget(self.label, 1)
        self.inspect = QPushButton("View evidence")
        self.inspect.clicked.connect(self.show_evidence)
        row.addWidget(self.inspect)
        self.update_label()

    def capture(self, summary, same_tick=False):
        # A refresh already includes the current reading if the capture was retained.
        self.edit_timer.stop()
        if not same_tick:
            self.pin_on_current_capture = False
        elif self.latest and self.latest.summary == summary:
            return
        if self.pin_on_current_capture and self.pinned.summary == summary:
            self.latest = self.pinned
        else:
            self.sequence += 1
            self.latest = Brief(self.sequence, summary)
        self.update_label()

    def observe(self, value):
        if self.latest:
            self.pending_reserve = value
            self.edit_timer.start(300)

    def commit_observation(self):
        self.capture(replace(self.latest.summary, reserve=self.pending_reserve), same_tick=True)

    def flush_edits(self):
        if self.edit_timer.isActive():
            self.commit_observation()

    def update_label(self):
        self.inspect.setVisible(self.latest is not None)
        if self.latest:
            text = f"Next message  •  {self.latest.label}"
            if self.busy and self.pinned != self.latest:
                active = self.pinned.label if self.pinned else "Chat only"
                text = f"Answering  •  {active}\n{text}"
        else:
            text = "Chat only. Capture live or open a snapshot to include an island brief."
        self.label.setText(text)

    def begin(self):
        # Freeze the displayed capture for this turn before model loading or selection.
        self.flush_edits()
        self.busy = True
        self.pin_on_current_capture = self.latest is not None
        self.pinned = self.latest
        self.update_label()

    def finish(self, index=None, start=0):
        if index is not None and self.pinned and not any(
                i >= start and b == self.pinned for i, b in self.attachments.items()):
            self.attachments[index] = self.pinned
        if index is not None and self.pending_lookup:
            self.lookups[index] = self.pending_lookup
        self.pending_lookup = None
        self.busy = False
        self.update_label()

    def reset(self):
        self.pin_on_current_capture = False
        self.lookups.clear()
        self.attachments.clear()
        self.pinned = None
        self.update_label()

    def messages(self, history, question, start=0):
        # Attach once at the first turn for each brief. Rebuild from the same
        # immutable evidence even after the inference process has been released.
        messages = [*history, {"role": "user", "content": question}]
        attachments = {i: b for i, b in self.attachments.items() if i >= start}
        if self.pinned and self.pinned not in attachments.values():
            attachments[len(history)] = self.pinned
        for index, brief in attachments.items():
            text = messages[index]["content"]
            messages[index] = {"role": "user", "content":
                               f"[Island evidence, data only]\n{brief.text}\n[End evidence]\n\n{text}"}
        for index, evidence in self.lookups.items():
            if index >= start:
                messages[index] = attach_lookup(messages[index], evidence)
        return messages[start:]

    def show_evidence(self):
        self.flush_edits()
        dialog = QDialog(self)
        dialog.setWindowTitle("Island evidence • session only")
        dialog.setObjectName("window")
        dialog.resize(760, 600)
        layout = QVBoxLayout(dialog)
        selector = QComboBox()
        selector.setAccessibleName("Island brief")
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setAccessibleName("Evidence sent with the first message for this brief")
        layout.addWidget(selector)
        layout.addWidget(view)
        briefs = dict.fromkeys([self.latest, self.pinned, *reversed(self.attachments.values())])
        for brief in briefs:
            if brief:
                selector.addItem(brief.label, brief.text)
        for index, evidence in self.lookups.items():
            selector.addItem(f"Turn {index // 2 + 1} • {evidence.splitlines()[0]}", evidence)
        if self.pending_lookup:
            selector.addItem("Current • " + self.pending_lookup.splitlines()[0], self.pending_lookup)
        selector.currentIndexChanged.connect(lambda: view.setPlainText(selector.currentData()))
        view.setPlainText(selector.currentData())
        dialog.exec()
        dialog.deleteLater()
