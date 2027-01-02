"""Qt controls for the local assistant. Only the GUI thread touches widgets."""
from queue import Empty
import re

from PySide6.QtCore import QByteArray, QEvent, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFont, QTextBlockFormat, QTextCharFormat, QTextCursor, QTextDocument,
)
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTextEdit, QToolTip, QVBoxLayout, QWidget,
)

from brief_panel import BriefPanel
from chat import LocalModel


def table_header(line, separator):
    if "|" not in line or "|" not in separator:
        return False
    cells = separator.strip().strip("|").split("|")
    return all(re.fullmatch(r":?-+:?", cell.strip()) for cell in cells)


def display_markdown(source):
    """Preserve prose line breaks without modifying code, table rows or history."""
    lines = source.replace("\r\n", "\n").split("\n")
    fence = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence = None
            continue
        opening = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
        if opening:
            fence = opening.group(1)
        elif (i > 0 and lines[i - 1].strip() and i + 1 < len(lines)
              and not line.startswith(("    ", "\t")) and table_header(line, lines[i + 1])):
            # Qt requires a blank line between a paragraph and a table.
            lines[i] = "\n" + line
        elif (stripped and i + 1 < len(lines) and lines[i + 1].strip()
              and not line.startswith(("    ", "\t")) and not line.endswith(("  ", "\\"))
              and not (stripped.startswith("|") or "|" in line and "|" in lines[i + 1])):
            lines[i] += "  "
    return "\n".join(lines)


def style_links(document, start):
    # Qt assigns an explicit foreground to Markdown anchors. Override only
    # those fragments, leaving bold, italics and their destinations intact.
    block = document.findBlock(start)
    links = []
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fragment = it.fragment()
            href = fragment.charFormat().anchorHref()
            if href and fragment.position() >= start:
                links.append((fragment.position(), fragment.length()))
            it += 1
        block = block.next()
    cursor = QTextCursor(document)
    for position, length in links:
        cursor.setPosition(position)
        cursor.setPosition(position + length, QTextCursor.KeepAnchor)
        style = QTextCharFormat()
        style.setForeground(QColor("#78dce8"))
        style.setFontUnderline(True)
        cursor.mergeCharFormat(style)


class Composer(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not self.isReadOnly():
            if event.modifiers() & Qt.ShiftModifier:
                self.insertPlainText("\n")
            elif not event.isAutoRepeat():
                self.submitted.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class Transcript(QTextEdit):
    def viewportEvent(self, event):
        if event.type() == QEvent.ToolTip:
            href = self.anchorAt(event.pos())
            if href:
                # Keep query separators literal and prevent rich-text detection.
                address = href.replace("<", "%3C").replace(">", "%3E")
                QToolTip.showText(event.globalPos(), address, self.viewport())
            else:
                QToolTip.hideText()
                event.ignore()
            return True
        return super().viewportEvent(event)

    def loadResource(self, resource_type, url):
        # Model output must never fetch files or network resources.
        return QByteArray()


class Assistant(QWidget):
    def __init__(self):
        super().__init__()
        self.model = None
        self.history = []
        self.pending = None
        self.poll = QTimer(self)
        self.poll.setInterval(35)
        self.poll.timeout.connect(self.drain)
        self.preview = QTimer(self)
        self.preview.setSingleShot(True)
        self.preview.setInterval(120)
        self.preview.timeout.connect(self.render_preview)
        self.partial = []
        self.idle = QTimer(self)
        self.idle.setSingleShot(True)
        self.idle.timeout.connect(self.unload)

        self.setStyleSheet("""
            QPlainTextEdit, QTextEdit { background:#161e24; border:1px solid #344049;
                padding:12px; border-radius:8px; selection-background-color:#28534f; }
            QPlainTextEdit:focus { border-color:#62cbbb; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 10, 0, 0)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.status = QLabel("Model unloaded")
        self.status.setTextFormat(Qt.PlainText)
        self.status.setObjectName("live")
        self.status.setWordWrap(True)
        controls.addWidget(self.status, 1)
        controls.addWidget(QLabel("Unload after"))
        self.interval = QComboBox()
        self.interval.setAccessibleName("Unload after inactivity")
        for minutes in (5, 15, 30, 60):
            self.interval.addItem(f"{minutes} min idle", minutes * 60000)
        self.interval.addItem("Manual only", 0)
        self.interval.setCurrentIndex(1)
        self.interval.currentIndexChanged.connect(self.arm_idle)
        controls.addWidget(self.interval)
        self.release = QPushButton("Unload model")
        self.release.clicked.connect(self.unload)
        controls.addWidget(self.release)
        self.clear = QPushButton("New chat")
        self.clear.clicked.connect(self.reset)
        controls.addWidget(self.clear)
        self.evidence = BriefPanel()
        layout.addWidget(self.evidence)
        self.transcript = Transcript()
        self.transcript.setReadOnly(True)
        self.transcript.setUndoRedoEnabled(False)
        self.transcript.setAccessibleName("Conversation")
        self.transcript.setPlaceholderText("Describe a change on your island or discuss a design decision.")
        layout.addWidget(self.transcript, 1)
        self.error = QLabel()
        self.error.setObjectName("error")
        self.error.setTextFormat(Qt.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.prompt = Composer()
        self.prompt.setFixedHeight(98)
        self.prompt.setAccessibleName("Message")
        self.prompt.setPlaceholderText("Message the assistant…   Enter to send   •   Shift+Enter for a new line")
        self.prompt.textChanged.connect(self.controls)
        row.addWidget(self.prompt, 1)
        self.send = QPushButton("Send")
        self.send.setObjectName("open")
        self.send.clicked.connect(self.submit)
        actions = QVBoxLayout()
        actions.addWidget(self.send)
        self.investigate = QPushButton("Investigate")
        self.investigate.setToolTip("Ask the model to look up up to three products in the pinned capture before answering.")
        self.investigate.clicked.connect(lambda: self.submit(investigate=True))
        actions.addWidget(self.investigate)
        row.addLayout(actions)
        self.prompt.submitted.connect(self.submit)
        self.controls()

    def controls(self):
        busy = self.pending is not None
        closing = self.model is not None and self.model.stop.is_set()
        self.send.setEnabled(not busy and not closing and bool(self.prompt.toPlainText().strip()))
        self.investigate.setEnabled(self.send.isEnabled() and self.evidence.latest is not None)
        self.prompt.setReadOnly(busy)
        self.prompt.setAcceptDrops(False)
        self.prompt.viewport().setAcceptDrops(False)
        self.release.setEnabled(self.model is not None and not closing)
        self.release.setText("Stop and unload" if busy else "Unload model")
        self.clear.setEnabled(not busy and not self.transcript.document().isEmpty())

    def reset(self):
        self.history.clear()
        self.evidence.reset()
        self.transcript.clear()
        self.prompt.clear()
        self.error.hide()
        self.controls()
        self.prompt.setFocus()

    def arm_idle(self):
        self.idle.stop()
        if self.model and not self.model.stop.is_set() and self.pending is None and self.interval.currentData():
            self.idle.start(self.interval.currentData())

    def submit(self, *, investigate=False):
        if not self.send.isEnabled():
            return
        self.idle.stop()
        self.error.hide()
        self.pending = self.prompt.toPlainText().strip()
        self.prompt.clear()
        self.evidence.begin()
        brief = self.evidence.pinned
        self.investigation = brief if investigate else None
        name = "Investigate" if investigate else "You"
        self.speaker(f"{name}  •  B{brief.number}" if brief else "You", "#ffbb54")
        self.append(self.pending)
        self.speaker("Assistant", "#62cbbb")
        self.answer_start = self.transcript.textCursor().position()
        if self.model is None:
            self.status.setText("Loading local model…")
            self.model = LocalModel()
            self.poll.start()
        else:
            self.ask()
        self.controls()

    def ask(self):
        self.status.setText("Selecting products…" if self.investigation else "Thinking…")
        self.model.send(self.evidence.messages(self.history, self.pending), self.investigation)
        self.investigation = None

    def speaker(self, name, color):
        cursor = QTextCursor(self.transcript.document())
        cursor.movePosition(QTextCursor.End)
        if not self.transcript.document().isEmpty():
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            cursor.insertBlock()
        style = QTextCharFormat()
        style.setFontWeight(QFont.Bold)
        style.setForeground(QColor(color))
        cursor.insertText(name, style)
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
        self.transcript.setTextCursor(cursor)
        self.transcript.ensureCursorVisible()

    def append(self, text):
        bar = self.transcript.verticalScrollBar()
        follow = bar.value() == bar.maximum()
        cursor = QTextCursor(self.transcript.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        if follow:
            bar.setValue(bar.maximum())

    def render_preview(self):
        if self.partial:
            self.format_answer("".join(self.partial))

    def format_answer(self, markdown):
        # Reparse only the current answer as delimiters and table rows arrive.
        bar = self.transcript.verticalScrollBar()
        follow = bar.value() == bar.maximum()
        cursor = QTextCursor(self.transcript.document())
        cursor.setPosition(self.answer_start)
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        cursor.setBlockFormat(QTextBlockFormat())
        cursor.setCharFormat(QTextCharFormat())
        cursor.insertMarkdown(display_markdown(markdown),
                              QTextDocument.MarkdownDialectGitHub | QTextDocument.MarkdownNoHTML)
        style_links(self.transcript.document(), self.answer_start)
        cursor.endEditBlock()
        if follow:
            bar.setValue(bar.maximum())

    def drain(self):
        while self.model:
            try:
                event, value = self.model.events.get_nowait()
            except Empty:
                break
            if event == "closed":
                self.poll.stop()
                self.idle.stop()
                self.model = None
                self.status.setToolTip("")
                self.status.setText("Model unloaded")
                if value:
                    self.failed(value)
                self.controls()
            elif self.model.stop.is_set():
                continue
            elif event == "ready":
                self.status.setToolTip(value)
                self.ask()
            elif event == "lookup":
                self.evidence.pending_lookup = value
                self.status.setText("Product lookup in View evidence • Thinking…")
            elif event == "text":
                self.status.setText("Responding…")
                self.partial.append(value)
                if not self.preview.isActive():
                    self.preview.start()
            elif event in ("done", "retry"):
                if event == "retry":
                    self.failed(value)
                else:
                    self.preview.stop()
                    self.partial.clear()
                    self.format_answer(value)
                    self.evidence.finish(len(self.history))
                    self.history.extend([{"role": "user", "content": self.pending},
                                         {"role": "assistant", "content": value}])
                    self.pending = None
                self.status.setText("Model ready")
                self.controls()
                self.arm_idle()
            elif event == "error":
                self.failed(value)
                self.unload()

    def failed(self, message):
        self.investigation = None
        bar = self.transcript.verticalScrollBar()
        follow = self.pending is not None and bar.value() == bar.maximum()
        if self.pending is not None:
            self.preview.stop()
            self.render_preview()
            self.partial.clear()
            cursor = QTextCursor(self.transcript.document())
            cursor.movePosition(QTextCursor.End)
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            cursor.insertText("[Incomplete turn • excluded from conversation history]", QTextCharFormat())
            self.evidence.finish()
            self.prompt.setPlainText(self.pending)
            self.pending = None
        self.error.setText(message)
        self.error.show()
        if follow:
            self.layout().activate()
            bar.setValue(bar.maximum())

    def unload(self):
        self.idle.stop()
        if self.model:
            if self.pending is not None:
                self.failed("Stopped. Edit or resend your message.")
            self.status.setText("Unloading…")
            self.model.unload()
            self.controls()

    def shutdown(self):
        self.preview.stop()
        self.idle.stop()
        self.poll.stop()
        if self.model:
            self.model.unload()
