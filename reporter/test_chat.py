import io
import os
from contextlib import contextmanager
import json
from pathlib import Path
from threading import Event
import unittest
import tempfile
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import QEvent, Qt, QTimer
    from PySide6.QtGui import QHelpEvent
    from PySide6.QtWidgets import QToolTip, QDialog, QPlainTextEdit, QComboBox
    from PySide6.QtTest import QTest
    from dashboard import QApplication, Dashboard
except ModuleNotFoundError as exc:
    if exc.name != "PySide6":
        raise
    raise unittest.SkipTest("Install requirements.txt to exercise chat")

from test_dashboard import snapshot, island_snapshot
from local_inference import Session, ContextFull
from assistant_panel import display_markdown


@contextmanager
def synthetic_server(*args, **kwargs):
    yield Session(1234, 0, 1, Mock(poll=lambda: None))


def stream(answer=b"Idle", finish=b"stop"):
    return io.BytesIO(b'data: {"choices":[{"delta":{"reasoning_content":"private"}}]}\n'
                      b'data: {"choices":[{"delta":{"content":"' + answer +
                      b'"},"finish_reason":"' + finish + b'"}]}\n'
                      b'data: {"usage":{"prompt_tokens":123}}\ndata: [DONE]\n')


def selection(names, function="inspect_products", call_id="test-call"):
    arguments = json.dumps({"products": names})
    parts = [{"index": 0, "type": "function", "id": call_id,
              "function": {"name": function, "arguments": arguments[:4]}},
             {"index": 0, "function": {"arguments": arguments[4:]}}]
    events = [{"choices": [{"delta": {"tool_calls": [part]}}]} for part in parts]
    events.append({"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
    return io.BytesIO(b"".join(b"data: " + json.dumps(event).encode() + b"\n" for event in events)
                      + b"data: [DONE]\n")


class ChatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def mocked(self, *args, **kwargs):
        mock = patch(*args, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def setUp(self):
        self.config = self.mocked("chat.configuration", return_value=("server", Path("model.gguf"), None, None))
        self.server = self.mocked("chat.server", side_effect=synthetic_server)
        self.requests = self.mocked("chat.request", side_effect=lambda *args, **kw: stream())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.note_path = Path(folder.name) / "discussion.json"
        self.mocked("discussion.NOTE_PATH", self.note_path)
        self.window = Dashboard()
        self.addCleanup(self.window.close)
        self.window.show()
        self.window.tabs.setCurrentIndex(3)
        self.panel = self.window.assistant

    def wait(self, condition):
        for _ in range(300):
            QTest.qWait(10)
            if condition():
                return
        self.fail(self.panel.status.text() + " " + self.panel.error.text())

    def send(self, text):
        self.panel.prompt.setPlainText(text)
        self.panel.send.click()

    def note_dialog(self, action, text=None, before=None, failed=False):
        clicked = []

        def interact():
            dialog = self.app.activeModalWidget()
            try:
                if text is not None:
                    dialog.editor.setPlainText(text)
                if before:
                    before(dialog)
                button = {"save": dialog.save, "use": dialog.use,
                          "discard": dialog.discard}[action]
                button.click()
                clicked.append((dialog.action, dialog.isVisible(), dialog.editor.toPlainText(),
                                dialog.warning.text()))
            finally:
                dialog.close()

        QTimer.singleShot(0, interact)
        self.panel.edit_note()
        self.assertEqual(len(clicked), 1)
        result, visible, draft, warning = clicked[0]
        self.assertEqual(result, None if failed else action)
        self.assertEqual(visible, failed)
        if failed:
            if text is not None:
                self.assertEqual(draft, text)
            self.assertTrue(warning)
        return warning

    def test_first_save_and_inactive_discard_preserve_turns(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.send("Compare east and west routes")
        self.wait(lambda: len(self.panel.history) == 2)
        self.note_dialog("save", "Try east first")
        self.send("And the other one?")
        self.wait(lambda: len(self.panel.history) == 4)
        sent = str(self.requests.call_args.args[2]["messages"])
        self.assertIn("Compare east and west routes", sent)
        self.assertIn("Try east first", sent)
        self.assertIn("Player note", self.panel.transcript.toPlainText())
        self.panel.reset()
        self.send("Check a new design")
        self.wait(lambda: len(self.panel.history) == 2)
        self.note_dialog("discard")
        self.send("Any concerns?")
        self.wait(lambda: len(self.panel.history) == 4)
        sent = str(self.requests.call_args.args[2]["messages"])
        self.assertIn("Check a new design", sent)
        self.assertNotIn("Try east first", sent)

    def test_reload_preserves_open_draft_and_signals_detachment_before_chat(self):
        d = island_snapshot()
        self.window.display_capture(d, captured_at=1)
        self.note_dialog("save", "Original decision")
        d["game"]["sessionId"] = "reload"
        warning = self.note_dialog("save", "Unfinished plan", failed=True,
                                   before=lambda _: self.window.display_capture(d, captured_at=2))
        self.assertIn("Save changed", warning)
        self.assertFalse(self.panel.detached.isHidden())
        self.assertIsNone(self.panel.note)
        self.assertFalse(self.panel.history)
        self.note_dialog("use")
        self.assertEqual(self.panel.note.text, "Original decision")
        self.assertTrue(self.panel.detached.isHidden())

    def test_carry_plan_unchanged_saves_at_earlier_tick(self):
        from discussion import read_note
        d = island_snapshot()
        self.window.display_capture(d, captured_at=1)
        self.note_dialog("save", "Test the west route first.")
        d["game"].update(tick=9, sessionId="reload")
        self.window.display_capture(d, captured_at=2)
        self.note_dialog("save", before=lambda dialog: dialog.prepare.click())
        saved = read_note()
        self.assertEqual(saved.text, "Test the west route first.")
        self.assertEqual(saved.capture, self.panel.capture)
        self.assertEqual(saved, self.panel.note)

    def test_carry_plan_requires_new_save_on_earlier_timeline(self):
        d = island_snapshot()
        self.window.display_capture(d, captured_at=1)
        self.note_dialog("save", "Try west. Depot full.")
        d["game"].update(tick=9, sessionId="reload")
        self.window.display_capture(d, captured_at=2)
        states = []

        def prepare(dialog):
            states.append((dialog.use.isEnabled(), dialog.save.isEnabled()))
            dialog.prepare.click()
            states.append((dialog.editor.toPlainText(), dialog.editor.isReadOnly(), dialog.use.isEnabled()))
            dialog.editor.setPlainText("Try west.")

        self.note_dialog("save", before=prepare)
        self.assertEqual(states, [(False, False), ("Try west. Depot full.", False, False)])
        self.assertEqual(self.panel.note.capture.tick, 9)
        self.assertEqual(self.panel.note.text, "Try west.")

    def test_resume_confirm_correct_and_discard(self):
        d = island_snapshot()
        d["game"]["gameId"] = "private-island"
        self.window.display_capture(d, captured_at=1)
        self.note_dialog("save", "Sorter idle. Test east first.")
        self.assertFalse(self.server.called)
        self.window.close()
        self.window = Dashboard()
        self.addCleanup(self.window.close)
        self.panel = self.window.assistant
        from discussion import Discussion
        preview = Discussion(self.panel, None)
        self.assertIn("Sorter idle", preview.editor.toPlainText())
        self.assertFalse(preview.use.isEnabled())
        d["game"].update(sessionId="new", tick=20)
        self.window.display_capture(d, captured_at=2)
        self.assertIsNone(self.panel.note)
        self.note_dialog("use")
        self.assertFalse(self.server.called)
        self.send("Still sensible?")
        self.wait(lambda: len(self.panel.history) == 2)
        sent = str(self.requests.call_args.args[2]["messages"])
        self.assertIn("Sorter idle", sent)
        self.assertIn("tick 10", sent)
        self.assertIn("tick 20", sent)
        self.assertNotIn("private-island", sent)
        self.panel.release.click()
        self.wait(lambda: self.panel.model is None)
        self.note_dialog("save", "Sorter commissioned")
        self.send("What changed?")
        self.wait(lambda: len(self.panel.history) == 4)
        sent = str(self.requests.call_args.args[2]["messages"])
        self.assertNotIn("Sorter idle", sent)
        self.assertIn("Sorter commissioned", sent)
        self.note_dialog("discard")
        self.assertFalse(self.note_path.exists())
        self.send("Next?")
        self.wait(lambda: len(self.panel.history) == 6)
        sent = str(self.requests.call_args.args[2]["messages"])
        self.assertNotIn("Sorter commissioned", sent)
        self.assertIn("tick 20", sent)

    def test_note_is_pinned_during_load_and_detached_on_session_change(self):
        d = island_snapshot()
        self.window.display_capture(d, captured_at=1)
        self.note_dialog("save", "Check east overflow")
        self.send("Original plan?")
        d["game"].update(sessionId="restart", tick=11)
        self.window.display_capture(d, captured_at=2)
        self.wait(lambda: len(self.panel.history) == 2)
        self.assertIn("Check east overflow", str(self.requests.call_args))
        self.assertIsNone(self.panel.note)
        self.send("Assess again")
        self.wait(lambda: len(self.panel.history) == 4)
        self.assertNotIn("Check east overflow", str(self.requests.call_args))
        self.assertNotIn("Original plan?", str(self.requests.call_args))
        self.assertIn("tick 11", str(self.requests.call_args))

    def test_unreadable_note_does_not_prevent_chat_or_replacement(self):
        self.note_path.write_text("{")
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.note_dialog("save", "Inspect depot")
        with patch("discussion.store", side_effect=OSError):
            self.assertIn("Could not update", self.note_dialog("discard", failed=True))
            self.note_dialog("save", "Keep my draft", failed=True)
        self.assertTrue(self.note_path.exists())
        self.assertEqual(self.panel.note.text, "Inspect depot")
        self.panel.reset()
        self.assertIsNone(self.panel.note)
        self.assertTrue(self.note_path.exists())

    def test_note_isolation_and_timeline(self):
        from discussion import Discussion
        d = island_snapshot()
        self.window.display_capture(d, captured_at=1)
        self.note_dialog("save", "Local ore only")
        d["game"]["tick"] += 1
        self.window.display_capture(d, captured_at=2)
        self.assertIsNotNone(self.panel.note)
        d["game"]["tick"] = 1
        self.window.display_capture(d, captured_at=3)
        self.assertIsNone(self.panel.note)
        dialog = Discussion(self.panel, self.panel.capture)
        self.assertFalse(dialog.use.isEnabled())
        self.assertFalse(dialog.save.isEnabled())
        dialog.start_new()
        self.assertEqual(dialog.editor.toPlainText(), "")
        d["game"].update(gameId="another", tick=40)
        self.window.display_capture(d, filename="other.zip")
        self.assertFalse(Discussion(self.panel, self.panel.capture).use.isEnabled())
        self.send("Where next?")
        self.wait(lambda: len(self.panel.history) == 2)
        self.assertNotIn("Local ore only", str(self.requests.call_args))
        del d["game"]["gameId"]
        self.window.display_capture(d, filename="legacy.zip")
        self.assertIsNone(self.panel.note)
        self.assertTrue(Discussion(self.panel, self.panel.capture).use.isEnabled())

    def test_investigation_uses_pin_and_replays_inspectable_results(self):
        w, panel = self.window, self.panel
        panel.prompt.setPlainText("Check iron and coal")
        first = island_snapshot()
        first["game"]["gameId"] = "private-save"
        del first["history_monthly"]["products"]["Product_Coal"]["dumped"]
        w.display_capture(first, filename="private-file.zip")
        self.requests.side_effect = [selection(["Iron", "Coal"]), stream(),
                                     selection(["Iron"]), stream()]
        panel.send.click()
        newer = island_snapshot()
        newer["stats"]["products"]["Product_Iron"]["quantity"] = 777
        w.display_capture(newer, captured_at=2)
        self.wait(lambda: len(panel.history) == 2)
        evidence = panel.evidence.lookups[0]
        self.assertIn("B1", evidence)
        self.assertIn("Iron total: 384 at capture. Stored: 288", evidence)
        self.assertIn("produced: 65 / 130 / 130", evidence)
        self.assertIn("Coal total: 0", evidence)
        self.assertIn("dumped: unknown / unknown / unknown", evidence)
        self.assertNotIn("999", evidence)
        self.assertNotIn("777", evidence)
        self.assertNotIn("private-", str(self.requests.call_args_list))
        self.assertEqual(self.requests.call_count, 2)
        prompt = self.requests.call_args.args[2]["messages"][-1]
        self.assertIn(evidence, prompt["content"])
        with patch.object(QDialog, "exec", autospec=True):
            panel.evidence.inspect.click()
            dialog = panel.evidence.findChild(QDialog)
            selector = dialog.findChild(QComboBox)
            selector.setCurrentIndex(selector.count() - 1)
            self.assertEqual(dialog.findChild(QPlainTextEdit).toPlainText(), evidence)
        panel.release.click()
        self.wait(lambda: panel.model is None)
        panel.prompt.setPlainText("And iron now?")
        QTest.keyClick(panel.prompt, Qt.Key_Return)
        self.wait(lambda: len(panel.history) == 4)
        self.assertNotIn(evidence, str(self.requests.call_args_list[2:]))
        self.assertNotIn("Check iron and coal", str(self.requests.call_args_list[2:]))
        self.assertEqual(evidence, panel.evidence.lookups[0])
        self.assertIn("Iron total: 777", panel.evidence.lookups[2])
        self.assertIn("B2", panel.evidence.lookups[2])
        self.assertIn(panel.evidence.latest.text, self.requests.call_args_list[2].args[2]["messages"][-1]["content"])
        panel.clear.click()
        self.assertFalse(panel.evidence.lookups)

    def test_auto_selection_can_skip_lookup_and_chat_only_skips_selection(self):
        self.send("Hi")
        self.wait(lambda: len(self.panel.history) == 2)
        self.assertEqual(self.requests.call_count, 1)
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.send("Explain your role")
        self.wait(lambda: len(self.panel.history) == 4)
        self.assertEqual(self.requests.call_count, 2)
        self.assertNotIn("tools", self.requests.call_args_list[0].args[2])
        self.assertIn("tools", self.requests.call_args.args[2])
        self.assertFalse(self.panel.evidence.lookups)
        sent = self.requests.call_args.args[2]["messages"][-1]["content"]
        self.assertIn(self.panel.evidence.latest.text, sent)
        self.assertNotIn("[Product evidence", sent)

    def test_native_expansion_tool_rounds_are_bounded_and_inspectable(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [selection(["Diesel"]), selection(["Coal", "Copper"], call_id="second"),
                                     stream(b"Check demand")]
        self.send("planning a major expansion will my deisel support and what product is most likely to limit me?")
        self.wait(lambda: len(self.panel.history) == 2)
        first, followup, final = [call.args[2] for call in self.requests.call_args_list]
        self.assertEqual(first["tools"], followup["tools"])
        self.assertEqual(followup["messages"][:-2], first["messages"])
        result = followup["messages"][-1]
        self.assertEqual(result["role"], "tool")
        self.assertEqual(result["tool_call_id"], "test-call")
        self.assertIn("Diesel total: 205", result["content"])
        self.assertEqual(first["tool_choice"], "required")
        self.assertEqual(followup["tool_choice"], "auto")
        self.assertEqual(final["tool_choice"], "none")
        self.assertEqual(final["messages"][:-2], followup["messages"])
        evidence = self.panel.evidence.lookups[0]
        for product in ("Diesel", "Coal", "Copper"):
            self.assertIn(product + " total:", evidence)
        self.assertEqual(evidence, result["content"] + "\n\n" + final["messages"][-1]["content"])
        self.assertEqual(self.panel.history[-1]["content"], "Check demand")

    def test_partial_planning_calls_and_fourth_product_notice(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [selection(["Iron"]), selection(["Coal", "Copper"], call_id="second"),
                                     stream(), stream()]
        self.send("Can iron, coal, copper and diesel support an expansion?")
        self.wait(lambda: len(self.panel.history) == 2)
        first, second, final = [call.args[2] for call in self.requests.call_args_list]
        self.assertEqual([p["tool_choice"] for p in (first, second, final)], ["required", "required", "none"])
        self.assertIn("Still to inspect: Coal, Copper", second["messages"][-1]["content"])
        notice = "Three-product limit. Not checked: Diesel"
        self.assertIn(notice, self.panel.error.text())
        self.assertTrue(self.panel.error.isVisible())
        self.assertNotIn("failed", self.panel.error.text())
        self.assertIn(notice, first["messages"][-1]["content"])
        self.assertIn(notice, self.panel.evidence.lookups[0])
        self.assertNotIn("Diesel total:", self.panel.evidence.lookups[0])
        self.assertNotIn("Still to inspect", self.panel.evidence.lookups[0])
        self.send("How much diesel do I have?")
        self.wait(lambda: len(self.panel.history) == 4)
        direct = self.requests.call_args.args[2]
        self.assertEqual(direct["tools"], first["tools"])
        self.assertEqual(direct["tool_choice"], "none")
        self.assertFalse(self.panel.error.isVisible())

    def test_partial_then_invalid_preserves_evidence_and_budget(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [selection(["Iron"]), selection(["Water"]), stream()]
        self.send("Can iron and coal support an expansion?")
        self.wait(lambda: len(self.panel.history) == 2)
        evidence = self.panel.evidence.lookups[0]
        self.assertEqual(evidence.count("Iron total:"), 1)
        self.assertEqual(evidence.count("Coal total:"), 1)
        self.assertNotIn("Water total:", evidence)
        self.assertIn(evidence, self.requests.call_args.args[2]["messages"][-1]["content"])
        self.assertIn("Tool call failed", self.panel.error.text())

    def test_http_rejection_before_output_retries_once_with_tools_disabled(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [RuntimeError("HTTP 500: tool parse failed"), stream(b"Recovered")]
        self.send("Hello")
        self.wait(lambda: self.panel.pending is None)
        first, retry = [call.args[2] for call in self.requests.call_args_list]
        self.assertEqual(first["tool_choice"], "auto")
        self.assertEqual(retry["tool_choice"], "none")
        self.assertEqual(first["tools"], retry["tools"])
        self.assertEqual(first["messages"], retry["messages"])
        self.assertIn("Product lookup failed", self.panel.error.text())
        self.assertNotIn("HTTP 500", self.panel.error.text())
        self.assertEqual(self.panel.history[-1]["content"], "Recovered")
        self.assertIsNotNone(self.panel.model)
        self.assertFalse(self.panel.model.stop.is_set())

    def test_stream_error_before_visible_text_preserves_validated_lookup(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        error = io.BytesIO(b'data: {"choices":[{"delta":{"content":"  "}}]}\n'
                           b'data: {"error":{"message":"failed to parse tool"}}\n')
        self.requests.side_effect = [selection(["Iron"]), error, stream(b"Recovered")]
        self.send("Check iron")
        self.wait(lambda: self.panel.pending is None)
        self.assertEqual(self.requests.call_count, 3)
        retry = self.requests.call_args.args[2]
        self.assertEqual(retry["tool_choice"], "none")
        self.assertIn("Iron total: 384", retry["messages"][-1]["content"])
        self.assertIn(self.panel.evidence.lookups[0], retry["messages"][-1]["content"])
        self.assertEqual(self.panel.history[-1]["content"], "Recovered")

    def test_failed_fallback_stops_after_one_retry(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [RuntimeError("HTTP 500"), RuntimeError("retry failed")]
        self.send("Hello")
        self.wait(lambda: self.panel.pending is None)
        self.assertEqual(self.requests.call_count, 2)
        self.assertIn("retry failed", self.panel.error.text())
        self.assertFalse(self.panel.history)
        self.assertEqual(self.panel.prompt.toPlainText(), "Hello")

    def test_interrupted_ordinary_answer_is_not_retried_as_lookup_failure(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [io.BytesIO(b'data: {"choices":[{"delta":{"content":"partial"}}]}\n')]
        self.send("Hello")
        self.wait(lambda: self.panel.pending is None)
        self.assertEqual(self.requests.call_count, 1)
        self.assertIn("Answer interrupted", self.panel.error.text())
        self.assertNotIn("lookup", self.panel.error.text())
        self.assertIn("partial", self.panel.transcript.toPlainText())
        self.assertFalse(self.panel.history)
        self.assertEqual(self.panel.prompt.toPlainText(), "Hello")

    def test_stop_during_product_call_does_not_launch_followup(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        entered, release, finished = Event(), Event(), Event()
        self.addCleanup(release.set)

        @contextmanager
        def blocked(*args, **kwargs):
            entered.set()
            release.wait(5)
            yield selection(["Diesel"])
            finished.set()

        self.requests.side_effect = blocked
        self.send("Check diesel")
        self.wait(entered.is_set)
        self.panel.release.click()
        release.set()
        self.wait(lambda: finished.is_set() and self.panel.model is None)
        self.assertEqual(self.requests.call_count, 1)
        self.assertFalse(self.panel.history)
        self.assertFalse(self.panel.evidence.lookups)
        self.assertIsNone(self.panel.evidence.pending_lookup)

    def test_rejected_second_call_keeps_only_first_validated_result(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [selection(["Iron", "Diesel"]),
                                     selection(["Copper", "Water"], call_id="over-limit"), stream()]
        self.send("Check recent flows")
        self.wait(lambda: len(self.panel.history) == 2)
        self.assertTrue(self.panel.error.isVisible())
        evidence = self.panel.evidence.lookups[0]
        self.assertIn("Diesel total: 205", evidence)
        self.assertNotIn("Water total:", evidence)
        retry = self.requests.call_args.args[2]
        self.assertEqual(retry["tool_choice"], "none")
        self.assertEqual(retry["tools"], self.requests.call_args_list[0].args[2]["tools"])
        self.assertIn(evidence, retry["messages"][-1]["content"])

    def test_misdirected_planning_call_preserves_named_product(self):
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [selection(["Coal"]), stream()]
        self.send("Can deisel support a major expansion?")
        self.wait(lambda: len(self.panel.history) == 2)
        self.assertIn("Tool call failed", self.panel.error.text())
        self.assertIn("Diesel total: 205", self.panel.evidence.lookups[0])
        self.assertNotIn("Coal total:", self.panel.evidence.lookups[0])
        self.assertEqual(self.requests.call_args.args[2]["tool_choice"], "none")

    def test_planning_matches_distinguish_ore_and_ambiguous_spelling(self):
        from investigation import planning_products
        names = ["Copper", "Copper ore", "Diesel"]
        self.assertEqual(planning_products("Expand copper ore and deisel", names), ["Copper ore", "Diesel"])
        self.assertEqual(planning_products("Plan abcde", ["bacde", "abdce"]), [])
        self.assertEqual(planning_products("Hello", names), [])

    def test_investigation_keeps_coverage_with_exact_product_and_basis(self):
        first = island_snapshot()
        del first["history_monthly"]["products"]["Product_Coal"]["dumped"]
        first["stats"]["products"]["Product_Water"]["quantity"] = 500000
        self.window.display_capture(first, captured_at=1)
        self.requests.side_effect = [selection(["Iron", "Copper", "Water"]), stream()]
        self.panel.prompt.setPlainText("Compare iron and copper")
        self.panel.send.click()
        self.wait(lambda: len(self.panel.history) == 2)
        evidence = self.panel.evidence.lookups[0]
        self.assertIn("Iron 6.6 months at recent net draw", evidence)
        self.assertIn("Iron 2.3 months without supply", evidence)
        self.assertIn("Copper 1.1 months without supply", evidence)
        self.assertIn("Copper 2.0 months at recent net draw", evidence)
        self.assertIn("Water 892.9 months without supply", evidence)
        self.assertIn("Water 3,488.4 months at recent net draw", evidence)
        self.assertNotIn("Copper ore", evidence)
        self.assertNotIn("9.2 months", evidence)

    def test_direct_inventory_questions_skip_model_selection_in_fresh_chats(self):
        first = island_snapshot()
        first["products"]["products"][-2]["name"] = "Concrete slab"
        first["products"]["products"][-1]["name"] = "Potato"
        self.window.display_capture(first, captured_at=1)
        for question, expected in [
            ("How much concrete do I have?", "Concrete slab total: 291"),
            ("How many concrete slabs do I have?", "Concrete slab total: 291"),
            ("Concrete slabs?", "Concrete slab total: 291"),
            ("How many potatos do I have?", "Potato total: 1,220"),
            ("How many potatoes do we have?", "Potato total: 1,220"),
            ("How much copper do I have?", "Copper total: 82"),
        ]:
            with self.subTest(question=question):
                self.requests.reset_mock()
                self.send(question)
                self.wait(lambda: len(self.panel.history) == 2)
                self.assertEqual(self.requests.call_count, 1)
                lookup = self.panel.evidence.lookups[0]
                self.assertIn(expected, lookup)
                self.assertNotIn("Copper ore", lookup)
                sent = self.requests.call_args.args[2]["messages"][-1]["content"]
                self.assertIn(lookup, sent)
                self.assertTrue(sent.endswith(question))
                self.panel.clear.click()

    def test_inventory_match_respects_capture_names(self):
        from investigation import inventory_name
        self.assertEqual(inventory_name("How much concrete do I have?", ["Concrete", "Concrete slab"]),
                         "concrete")
        self.assertIsNone(inventory_name("How much concrete do I have?", ["Concrete mixer"]))
        self.assertIsNone(inventory_name("How much copper do I have?", ["Copper ore"]))
        self.assertIsNone(inventory_name("How do I make concrete slabs?", ["Concrete slab"]))

    def test_tool_schema_uses_turn_catalog(self):
        first = island_snapshot()
        first["products"]["products"][-2]["name"] = "Concrete slab"
        self.window.display_capture(first, captured_at=1)
        self.requests.side_effect = [selection(["Concrete slab"]), stream(), stream()]
        self.send("Check concrete")
        self.window.display_capture(island_snapshot(), filename="different.zip")
        self.wait(lambda: len(self.panel.history) == 2)
        selector, answer = [call.args[2] for call in self.requests.call_args_list]
        schema = selector["tools"][0]["function"]["parameters"]["properties"]["products"]
        self.assertEqual(schema["maxItems"], 3)
        self.assertIn("Concrete slab", schema["items"]["enum"])
        self.assertNotIn("Sand", schema["items"]["enum"])
        self.assertEqual(answer["messages"][:-2], selector["messages"])
        self.assertEqual(answer["messages"][-1]["role"], "tool")
        self.assertNotIn("Current product catalog", str(answer))
        self.assertIn("Concrete slab total: 291", self.panel.evidence.lookups[0])
        self.send("And now?")
        self.wait(lambda: len(self.panel.history) == 4)
        schema = self.requests.call_args_list[2].args[2]["tools"][0]["function"]["parameters"]
        names = schema["properties"]["products"]["items"]["enum"]
        self.assertIn("Sand", names)
        self.assertNotIn("Concrete slab", names)

    def test_investigation_ambiguous_name_and_first_month(self):
        first = island_snapshot()
        first["game"]["date"] = "1-1-10"
        first["products"]["products"][0]["name"] = "iron"
        self.window.display_capture(first, filename="first.zip")
        self.requests.side_effect = [selection(["Iron", "Water"]), stream()]
        self.panel.prompt.setPlainText("Check Iron and Water")
        self.panel.send.click()
        self.wait(lambda: len(self.panel.history) == 2)
        evidence = self.panel.evidence.lookups[0]
        self.assertIn("unknown (ambiguous name)", evidence)
        self.assertIn("No completed month", evidence)
        self.assertNotIn("384", evidence)

    def test_failed_selection_answers_from_brief_and_incomplete_turn_is_excluded(self):
        panel = self.panel
        self.window.display_capture(island_snapshot(), captured_at=1)
        self.requests.side_effect = [selection(["Copper", "Iron", "Coal", "Water"]), stream(),
                                     selection(["Iron"], function="invalid"), stream(), selection(["Iron"]), stream(b"cut", b"length")]
        for index in (0, 2):
            self.send("Hello")
            self.wait(lambda: panel.pending is None)
            self.assertIn("Product lookup failed", panel.error.text())
            self.assertTrue(panel.error.isVisible())
            selector, answer = [call.args[2]["messages"] for call in self.requests.call_args_list[-2:]]
            self.assertEqual(selector[:-1], answer[:-1])
            self.assertTrue(selector[-1]["content"].startswith(answer[-1]["content"]))
            self.assertIn(panel.evidence.latest.text, answer[1]["content"])
            self.assertNotIn("Current product catalog", str(answer))
            self.assertEqual(len(panel.history), index + 2)
        self.send("Check iron")
        self.wait(lambda: panel.pending is None)
        self.assertEqual(self.requests.call_count, 6)
        self.assertFalse(panel.evidence.lookups)
        self.assertIsNone(panel.evidence.pending_lookup)
        self.assertEqual(len(panel.history), 4)

    def test_brief_inspection_and_reserve_edits(self):
        w, panel = self.window, self.panel
        evidence = panel.evidence
        w.display_capture(snapshot(), filename="private-filename.zip")
        w.reading.setText("0")
        self.wait(lambda: evidence.latest.summary.reserve == 0)
        brief = evidence.latest
        self.assertIn("player observation): 0%", brief.text)
        self.assertNotIn("private-filename", brief.text)
        self.assertIn("Archive", brief.label)
        self.assertNotIn("capture started", brief.label)
        self.assertIn(w.island.alerts.messages[0], brief.text)
        self.assertTrue(evidence.inspect.isVisible())
        self.assertIsNone(panel.model)
        with patch.object(QDialog, "exec", autospec=True):
            evidence.inspect.click()
            dialog = evidence.findChild(QDialog)
            self.assertEqual(dialog.findChild(QPlainTextEdit).toPlainText(), brief.text)
            self.assertEqual(dialog.findChild(QComboBox).currentText(), brief.label)
        self.config.assert_not_called()
        self.send("State?")
        self.wait(lambda: len(panel.history) == 2)
        w.reading.selectAll()
        QTest.keyClicks(w.reading, "75")
        self.wait(lambda: evidence.latest.summary.reserve == 75)
        self.assertEqual(evidence.latest.number, brief.number + 1)
        self.assertEqual(evidence.pinned, brief)
        self.assertIn("75%", evidence.latest.text)
        self.assertNotIn("75%", brief.text)
        self.assertIn(evidence.latest.label, evidence.label.text())
        w.reading.setText("0")
        self.wait(lambda: evidence.latest is brief)
        self.assertIn(brief.label, evidence.label.text())
        w.display_capture(snapshot(), filename="other.zip")
        w.reading.setText("0")
        self.wait(lambda: evidence.latest.summary == brief.summary)
        self.assertIsNot(evidence.latest, brief)
        self.assertIn(evidence.latest.label, evidence.label.text())
        panel.clear.click()
        self.assertIsNone(evidence.pinned)
        self.assertEqual(evidence.attachments, {})

    def test_send_commits_pending_reserve_and_new_capture_cancels_edits(self):
        w, evidence = self.window, self.panel.evidence
        w.display_capture(snapshot(), filename="first.zip")
        w.reading.setText("75")
        self.send("State?")
        self.assertEqual(evidence.pinned.summary.reserve, 75)
        w.reading.setText("30")
        w.display_capture(snapshot(), filename="second.zip")
        self.wait(lambda: len(self.panel.history) == 2)
        QTest.qWait(400)
        self.assertIsNone(evidence.latest.summary.reserve)

    def test_refresh_during_load_updates_next_turn_after_unload(self):
        w, panel = self.window, self.panel
        evidence = panel.evidence
        first = island_snapshot()
        first["game"]["gameId"] = "private-save"
        first["game"]["isPaused"] = True
        w.display_capture(first, captured_at=1)
        brief = evidence.latest
        self.assertIn("Live (paused)", brief.label)
        self.assertIn("capture started at tick", brief.label)
        self.assertNotIn("private-save", brief.text)
        w.display_capture(first, captured_at=2)
        self.assertIs(evidence.latest, brief)
        self.send("Assess")
        newer = island_snapshot()
        newer["game"].update(gameId="private-save", tick=11)
        newer["stats"]["products"]["Product_Iron"]["quantity"] = 300
        w.display_capture(newer, captured_at=3)
        latest = evidence.latest
        self.assertIn(brief.label, evidence.label.text())
        self.assertIn(latest.label, evidence.label.text())
        self.assertIn("Iron: 384 to 300 (-84)", latest.text)
        self.wait(lambda: len(panel.history) == 2)
        prompt = self.requests.call_args.args[2]["messages"][-1]["content"]
        self.assertIn(brief.text, prompt)
        self.assertNotIn(latest.text, prompt)
        panel.release.click()
        self.wait(lambda: panel.model is None)
        self.send("Follow up")
        self.wait(lambda: len(panel.history) == 4)
        sent = self.requests.call_args.args[2]["messages"]
        self.assertEqual(sent[1]["content"], prompt)
        self.assertIn(latest.text, sent[-1]["content"])
        self.assertNotIn(brief.text, sent[-1]["content"])
        self.assertIs(evidence.pinned, latest)
        self.send("Reassess")
        self.wait(lambda: len(panel.history) == 6)
        sent = self.requests.call_args.args[2]["messages"]
        self.assertEqual(sent[-1]["content"], "Reassess")
        self.assertEqual(list(evidence.attachments.values()), [brief, latest])
        self.assertIn("You  •  B1", panel.transcript.toPlainText())
        self.assertIn("You  •  B2", panel.transcript.toPlainText())
        self.assertEqual(panel.history[0]["content"], "Assess")
        with patch.object(QDialog, "exec", autospec=True):
            evidence.inspect.click()
            dialog = evidence.findChild(QDialog)
            selector = dialog.findChild(QComboBox)
            self.assertEqual(selector.count(), 2)
            selector.setCurrentIndex(1)
            self.assertEqual(dialog.findChild(QPlainTextEdit).toPlainText(), brief.text)

    def test_reset_and_archive_never_borrow_a_live_comparison(self):
        w = self.window
        d = island_snapshot()
        w.display_capture(d, captured_at=1)
        d["game"]["tick"] = 12
        w.display_capture(d, captured_at=2)
        self.assertIn("Changes since LIVE", self.panel.evidence.latest.text)
        d["game"]["tick"] = 1
        w.display_capture(d, captured_at=3)
        self.assertIn("New baseline", self.panel.evidence.latest.text)
        w.display_capture(snapshot(), filename="old.zip")
        self.assertNotIn("Changes since LIVE", self.panel.evidence.latest.text)
        self.assertIn("No live comparison", self.panel.evidence.latest.text)

    def test_composer_and_markdown_history(self):
        panel = self.panel
        prompt = panel.prompt
        prompt.setFocus()
        QTest.keyClick(prompt, Qt.Key_Return)
        self.assertIsNone(panel.model)
        QTest.keyClicks(prompt, "**Alder**")
        QTest.keyClick(prompt, Qt.Key_Return, Qt.ShiftModifier)
        QTest.keyClicks(prompt, "Idle")
        self.assertEqual(prompt.toPlainText(), "**Alder**\nIdle")
        self.assertIsNone(panel.model)
        self.requests.side_effect = lambda *a, **k: stream(b"**Status**: idle")
        QTest.keyClick(prompt, Qt.Key_Return)
        self.wait(lambda: len(panel.history) == 2)
        self.assertEqual(panel.history[0]["content"], "**Alder**\nIdle")
        self.assertEqual(panel.history[1]["content"], "**Status**: idle")
        text = panel.transcript.toPlainText()
        self.assertIn("**Alder**", text)
        self.assertIn("Status: idle", text)
        self.assertNotIn("**Status**", text)
        self.assertGreater(panel.transcript.document().find("Status").charFormat().fontWeight(), 500)
        QTest.keyClicks(prompt, "More")
        QTest.keyClick(prompt, Qt.Key_Enter)
        self.wait(lambda: len(panel.history) == 4)
        self.assertEqual(panel.transcript.toPlainText().count("Status: idle"), 2)
        self.assertEqual(self.requests.call_args.args[2]["messages"][2]["content"], "**Status**: idle")

    def test_live_markdown_only_renders_content_and_keeps_completed_source(self):
        panel = self.panel
        finish = Event()
        self.addCleanup(finish.set)
        markdown = "# Audit\n\n**Coal**\n\n|Area|State|\n|---|---|\n|Alder|Idle|"
        tail = "\n\n[Guide](https://example.com)\n\n## Findings\n\n- Stable"

        def chunks():
            for delta in ({"reasoning_content": "hidden"}, {"reasoning": "private"},
                          {"content": markdown}):
                yield b"data: " + json.dumps({"choices": [{"delta": delta}]}).encode() + b"\n"
            finish.wait(5)
            yield b"data: " + json.dumps({"choices": [{"delta": {"content": tail}}]}).encode() + b"\n"
            yield b'data: {"usage":{"prompt_tokens":100}}\n'
            yield b'data: [DONE]\n'

        @contextmanager
        def blocked(*args, **kwargs):
            yield chunks()

        self.requests.side_effect = blocked
        self.send("Show **sample**")
        doc = panel.transcript.document()
        self.wait(lambda: not doc.find("Alder").isNull())
        self.assertIsNotNone(doc.find("Alder").currentTable())
        self.assertGreater(doc.find("Coal").charFormat().fontWeight(), 500)
        self.assertNotIn("hidden", doc.toPlainText())
        self.assertNotIn("private", doc.toPlainText())
        self.assertEqual(panel.history, [])
        self.assertFalse(self.requests.call_args.args[2]["chat_template_kwargs"]["enable_thinking"])
        finish.set()
        self.wait(lambda: len(panel.history) == 2)
        self.assertEqual(doc.toPlainText().count("Alder"), 1)
        self.assertEqual(doc.toPlainText().count("Audit"), 1)
        self.assertIn("Show **sample**", doc.toPlainText())
        self.assertEqual(doc.find("Guide").charFormat().anchorHref(), "https://example.com")
        self.assertEqual(panel.history[-1]["content"], markdown + tail)

    def test_multiline_prose_and_visible_link(self):
        address = "https://example.com/?a=1&b=2"
        source = f"Iron 10\nCoal 20\n\n[Guide]({address})"
        self.requests.side_effect = lambda *a, **k: stream(json.dumps(source)[1:-1].encode())
        self.send("Materials")
        self.wait(lambda: len(self.panel.history) == 2)
        doc = self.panel.transcript.document()
        self.assertIn("Iron 10\nCoal 20", doc.toPlainText())
        self.assertEqual(self.panel.history[-1]["content"], source)
        link = doc.find("Guide").charFormat()
        self.assertEqual(link.foreground().color().name(), "#78dce8")
        self.assertTrue(link.fontUnderline())
        view = self.panel.transcript
        cursor = doc.find("Guide")
        cursor.setPosition(cursor.selectionStart() + 2)
        point = view.cursorRect(cursor).center()
        viewport = view.viewport()
        event = QHelpEvent(QEvent.ToolTip, point, viewport.mapToGlobal(point))
        self.addCleanup(QToolTip.hideText)
        self.app.sendEvent(viewport, event)
        self.assertEqual(QToolTip.text(), address)
        cursor = doc.find("Coal")
        point = view.cursorRect(cursor).center()
        with patch.object(QToolTip, "hideText") as hide:
            self.app.sendEvent(viewport, QHelpEvent(QEvent.ToolTip, point, viewport.mapToGlobal(point)))
            hide.assert_called_once()

    def test_table_immediately_after_prose(self):
        source = "Flows:\n|Area|State|\n|:---|---:|\n|Alder|Idle|"
        self.requests.side_effect = lambda *a, **k: stream(json.dumps(source)[1:-1].encode())
        self.send("Compare")
        self.wait(lambda: len(self.panel.history) == 2)
        doc = self.panel.transcript.document()
        self.assertEqual(doc.find("Alder").currentTable().columns(), 2)
        self.assertIn("Flows:", doc.toPlainText())
        self.assertEqual(self.panel.history[-1]["content"], source)
        fenced = "```text\n" + source + "\n```"
        self.assertEqual(display_markdown(fenced), fenced)
        self.assertEqual(display_markdown("Flows:\nA|B\n---|---\n1|2").splitlines()[1], "")

    def test_markdown_preserves_code_and_tables(self):
        for block in ("```text\nIron 10\nCoal 20\n```", "~~~\nA\nB\n~~~",
                      "    a\n    b", "|A|B|\n|---|---|\n|1|2|", "A|B\n---|---\n1|2"):
            self.assertEqual(display_markdown(block), block)

    def test_incomplete_marker_has_own_plain_block(self):
        for reply in (b"# Heading", b"- First item"):
            with self.subTest(reply=reply):
                self.requests.side_effect = lambda *a, **k: stream(reply, b"length")
                self.send("Continue")
                self.wait(self.panel.error.isVisible)
                marker = self.panel.transcript.document().find("Incomplete turn")
                self.assertFalse(marker.isNull())
                self.assertIsNone(marker.currentList())
                self.assertEqual(marker.blockFormat().headingLevel(), 0)
                self.assertLess(marker.charFormat().fontWeight(), 600)
                self.panel.clear.click()

    def test_markdown_table_and_no_html(self):
        panel = self.panel
        self.requests.side_effect = lambda *a, **k: stream(
            b"<b>Literal</b>\\n\\n|Area|State|\\n|---|---|\\n|Alder|Idle|")
        self.send("Compare")
        self.wait(lambda: len(panel.history) == 2)
        doc = panel.transcript.document()
        self.assertIn("<b>Literal</b>", doc.toPlainText())
        self.assertIsNotNone(doc.find("Alder").currentTable())

    def test_unload_reload_idle_and_new_chat(self):
        panel = self.panel
        self.assertTrue(panel.isVisible())
        self.assertIsNone(panel.model)
        self.send("Not commissioned")
        self.wait(lambda: len(panel.history) == 2)
        self.assertNotIn("private", panel.transcript.toPlainText())
        self.assertIn("Idle", panel.transcript.toPlainText())
        panel.interval.setCurrentIndex(4)
        self.assertFalse(panel.idle.isActive())
        panel.release.click()
        self.wait(lambda: panel.model is None)
        panel.interval.setCurrentIndex(0)
        self.send("What changed?")
        self.wait(lambda: len(panel.history) == 4)
        self.assertEqual(self.server.call_count, 2)
        messages = self.requests.call_args.args[2]["messages"]
        self.assertEqual(messages[1:], panel.history[:-1])
        self.assertTrue(panel.idle.isActive())
        panel.idle.start(10)
        self.wait(lambda: panel.model is None)
        self.assertEqual(len(panel.history), 4)
        panel.clear.click()
        self.assertEqual(panel.history, [])
        self.assertFalse(panel.transcript.toPlainText())

    def test_stream_while_switching_tabs_and_stopping(self):
        gate = Event()
        self.addCleanup(gate.set)

        def chunks():
            yield b'data: {"choices":[{"delta":{"content":"first"}}]}\n'
            gate.wait(5)
            yield b'data: {"choices":[{"delta":{"content":"late"}}]}\n'
            yield b'data: {"usage":{"prompt_tokens":123}}\ndata: [DONE]\n'

        @contextmanager
        def blocked(*args, **kwargs):
            yield chunks()

        self.requests.side_effect = blocked
        panel = self.panel
        self.send("Wait")
        self.wait(lambda: "first" in panel.transcript.toPlainText())
        self.window.display_capture(snapshot(), "Synthetic")
        self.assertTrue(panel.isVisible())
        self.assertFalse(self.window.copy.isVisible())
        self.window.tabs.setCurrentIndex(0)
        self.assertTrue(self.window.copy.isVisible())
        self.window.tabs.setCurrentIndex(3)
        panel.release.click()
        self.wait(lambda: panel.model is None)
        gate.set()
        self.assertEqual(panel.history, [])
        self.assertEqual(panel.prompt.toPlainText(), "Wait")
        self.assertNotIn("late", panel.transcript.toPlainText())

    def test_truncation_preserves_prior_turns(self):
        panel = self.panel
        self.send("Start")
        self.wait(lambda: len(panel.history) == 2)
        self.requests.side_effect = lambda *a, **k: stream(b"cut", b"length")
        self.send("Next")
        self.wait(panel.error.isVisible)
        self.assertTrue(panel.idle.isActive())
        self.assertTrue(panel.send.isEnabled())
        self.assertIn("Token limit", panel.error.text())
        self.assertEqual(len(panel.history), 2)
        self.assertEqual(panel.prompt.toPlainText(), "Next")

        self.requests.side_effect = lambda *a, **k: stream()
        panel.send.click()
        self.wait(lambda: len(panel.history) == 4)
        self.assertEqual(self.server.call_count, 1)
        self.assertEqual(self.requests.call_args.args[2]["messages"][1:], panel.history[:-1])

    def test_full_context_can_start_over_without_reload(self):
        panel = self.panel
        self.requests.side_effect = ContextFull("Choose New chat")
        self.send("Large prompt")
        self.wait(panel.error.isVisible)
        self.assertIn("New chat", panel.error.text())
        self.assertEqual(panel.history, [])
        self.assertEqual(panel.prompt.toPlainText(), "Large prompt")
        panel.clear.click()
        self.requests.side_effect = lambda *a, **k: stream()
        self.send("Small prompt")
        self.wait(lambda: len(panel.history) == 2)
        self.assertEqual(self.server.call_count, 1)

    def test_idle_exit_reports_code_and_reloads(self):
        process = Mock()
        process.poll.return_value = None

        @contextmanager
        def exiting(*args, **kwargs):
            yield Session(1234, 0, 1, process)

        self.server.side_effect = exiting
        panel = self.panel
        self.send("Start")
        self.wait(lambda: len(panel.history) == 2)
        process.poll.return_value = 3
        self.wait(lambda: panel.model is None)
        self.assertIn("code 3", panel.error.text())
        self.assertFalse(panel.idle.isActive())
        self.server.side_effect = synthetic_server
        self.send("Continue")
        self.wait(lambda: len(panel.history) == 4)
        self.assertEqual(self.server.call_count, 2)
        self.assertEqual(self.requests.call_args.args[2]["messages"][1:], panel.history[:-1])

    def test_stop_during_load_never_sends(self):
        starting = Event()

        @contextmanager
        def loading(*args, stop, **kwargs):
            starting.set()
            if stop.wait(5):
                raise InterruptedError("Cancelled")
            yield Session(1234, 0, 1, Mock(poll=lambda: None))

        self.server.side_effect = loading
        self.send("Cancel")
        self.wait(starting.is_set)
        self.panel.release.click()
        self.wait(lambda: self.panel.model is None)
        self.requests.assert_not_called()
        self.assertEqual(self.panel.history, [])
        self.assertTrue(self.panel.send.isEnabled())

    def test_missing_model_and_retry(self):
        self.config.side_effect = ValueError("No GGUF")
        self.send("Hello")
        self.wait(lambda: self.panel.model is None)
        self.assertTrue(self.window.live.isEnabled())
        self.assertEqual(self.panel.error.text(), "No GGUF")
        self.config.side_effect = None
        self.panel.send.click()
        self.wait(lambda: len(self.panel.history) == 2)
        model = self.panel.model
        self.window.close()
        self.assertTrue(model.stop.wait(1))
        model.owner.join(2)
        self.assertFalse(model.owner.is_alive())
