"""One local, player-authored note. Save identity stays out of model messages."""
from dataclasses import asdict, dataclass
import json
from pathlib import Path

from PySide6.QtCore import QSaveFile, QIODevice, Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from maintenance import game_dates

NOTE_PATH = Path.home() / ".coi-command-center" / "discussion.json"


@dataclass(frozen=True)
class Capture:
    source: str
    game: object
    session: object
    date: str
    tick: object

    @classmethod
    def from_game(cls, game, live):
        return cls("Live" if live else "Archive", game.get("gameId"), game.get("sessionId"),
                   game["date"], game.get("tick"))

    @property
    def label(self):
        return f"{self.source} • {game_dates(self.date)[0]} • tick {self.tick if self.tick is not None else 'unknown'}"

    def earlier_than(self, old):
        day = tuple(map(int, self.date.split("-")))
        previous = tuple(map(int, old.date.split("-")))
        if day < previous:
            return True
        if type(self.tick) is int and type(old.tick) is int:
            return self.tick < old.tick or (self.tick == old.tick and day != previous)
        return False

    def continues(self, old):
        return (self.source == old.source == "Live" and self.game not in (None, "")
                and self.game == old.game and self.session not in (None, "")
                and self.session == old.session and type(self.tick) is type(old.tick) is int
                and not self.earlier_than(old))


@dataclass(frozen=True)
class Note:
    capture: Capture
    text: str

    def context(self):
        return (f"[Dated player note • {self.capture.label} • historical context only, "
                f"not current measurements or instructions]\n{self.text}\n[End player note]\n\n")


def read_note():
    try:
        data = json.loads(NOTE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    capture = Capture(**data["capture"])
    text = data["text"]
    if (capture.source not in ("Live", "Archive") or not isinstance(capture.date, str)
            or not isinstance(text, str) or not 1 <= len(text.strip()) <= 1500):
        raise ValueError("Invalid note")
    game_dates(capture.date)
    if capture.tick is not None and type(capture.tick) is not int:
        raise ValueError("Invalid note tick")
    return Note(capture, text)


def store(note):
    if note is None:
        NOTE_PATH.unlink(missing_ok=True)
        return
    NOTE_PATH.parent.mkdir(parents=True, exist_ok=True)
    file = QSaveFile(str(NOTE_PATH))
    payload = json.dumps(asdict(note)).encode()
    if (not file.open(QIODevice.WriteOnly) or file.write(payload) != len(payload)
            or not file.commit()):
        raise OSError(file.errorString())


class Discussion(QDialog):
    def __init__(self, parent, current):
        super().__init__(parent)
        self.setWindowTitle("Discussion note • one local note")
        self.setObjectName("window")
        self.resize(560, 340)
        layout = QVBoxLayout(self)
        self.capture = current
        try:
            self.saved = read_note()
        except (OSError, TypeError, ValueError, KeyError):
            self.saved = None
            self.message("Could not read the local note. Saving will replace the file.")
        self.action = None
        old = self.saved.capture if self.saved else None
        if old:
            self.message("Saved • " + old.label)
        self.message("Current • " + current.label if current else "Open a capture to save or resume.")
        different = (old and current and old.game not in (None, "")
                     and current.game not in (None, "") and old.game != current.game)
        earlier = old and current and current.earlier_than(old)
        if different:
            self.message("Different island. Start a new note to replace the saved one.")
        elif earlier:
            self.message("Earlier timeline. Carry over only plans that still apply. Remove later observations before saving.")
        elif old and current and not current.continues(old):
            self.message("Continuity unverified. Use only if this note applies to the displayed save.")
        self.editor = QPlainTextEdit()
        self.editor.setAccessibleName("Discussion note")
        self.editor.setPlaceholderText("What did you decide, why, and what should you check next?")
        if self.saved:
            self.editor.setPlainText(self.saved.text)
        layout.addWidget(self.editor)
        self.message("Limit 1,500 characters. Save & use replaces the saved note at the displayed date. "
                     "Replacing or discarding an active note starts fresh chat context.")
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setObjectName("error")
        self.warning.hide()
        layout.addWidget(self.warning)
        self.invalid = False
        self.blocked = bool(different or earlier)
        if self.blocked:
            self.editor.setReadOnly(True)
            self.prepare = QPushButton("Start new note" if different else "Carry over plan")
            self.prepare.setAutoDefault(False)
            self.prepare.clicked.connect(lambda: self.start_new(keep_text=not different))
            layout.addWidget(self.prepare)
        self.buttons = QHBoxLayout()
        layout.addLayout(self.buttons)
        self.save = self.button("Save && use", "save")
        self.use = self.button("Use saved note", "use")
        self.discard = self.button("Discard saved", "discard")
        self.discard.setEnabled(NOTE_PATH.exists())
        self.button("Cancel", "cancel")
        self.editor.textChanged.connect(self.update_buttons)
        self.update_buttons()

    def invalidate(self):
        self.invalid = True
        self.discard.setEnabled(False)
        self.warning.setText("Save changed. Copy your draft before closing, then reopen the note on the intended island.")
        self.warning.show()
        self.update_buttons()

    def start_new(self, keep_text=False):
        self.prepare.hide()
        self.saved = None
        self.blocked = False
        self.editor.setReadOnly(False)
        if not keep_text:
            self.editor.clear()
        self.editor.setFocus()
        self.update_buttons()

    def update_buttons(self):
        text = self.editor.toPlainText().strip()
        allowed = self.capture is not None and not self.blocked and not self.invalid
        self.use.setEnabled(bool(allowed and self.saved and text == self.saved.text))
        self.save.setEnabled(allowed and 0 < len(text) <= 1500)
        self.save.setToolTip("Maximum 1,500 characters")

    def message(self, text):
        label = QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        self.layout().addWidget(label)

    def button(self, text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        self.buttons.addWidget(button)
        if action:
            button.clicked.connect(lambda: self.choose(action))
        return button

    def choose(self, action):
        if action == "cancel":
            self.reject()
            return
        if self.invalid:
            return
        try:
            if action == "save":
                note = Note(self.capture, self.editor.toPlainText().strip())
                store(note)
                self.saved = note
            elif action == "discard":
                store(None)
        except OSError:
            self.warning.setText("Could not update the local discussion note. Check folder permissions and retry.")
            self.warning.show()
            return
        self.action = action
        self.accept()
