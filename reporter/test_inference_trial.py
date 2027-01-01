import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import inference_trial as trial


class TrialTests(unittest.TestCase):
    def test_local_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaises(ValueError):
                trial.discover(folder)
            model = folder / "gemma-00001-of-00002.gguf"
            model.touch()
            (folder / "gemma-00002-of-00002.gguf").touch()
            self.assertEqual(trial.discover(folder), (model, None))
            projector = folder / "mmproj-f16.gguf"
            projector.touch()
            self.assertEqual(trial.discover(folder), (model, projector))
            (folder / "other.gguf").touch()
            with self.assertRaises(ValueError):
                trial.discover(folder)

    def test_incomplete_stream(self):
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            trial.read_stream(io.BytesIO(b'data: {"choices":[]}\n'))

    def test_reasoning_is_separate_from_visible_output(self):
        stream = io.BytesIO(b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n'
                            b'data: {"choices":[{"delta":{"reasoning_content":"hidden"}}]}\n'
                            b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n'
                            b'data: {"usage":{"prompt_tokens":123}}\ndata: [DONE]\n')
        with patch.object(trial.time, "perf_counter", side_effect=[1, 3]):
            self.assertEqual(trial.read_stream(stream), (1, 3, 123, "Hello"))

    def test_trial_uses_reported_capacity_and_resends_conversation(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'[{"n_ctx":4096}]')

            def do_POST(self):
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'data: {"choices":[{"delta":{"content":"Idle"}}]}\n'
                                 b'data: {"usage":{"prompt_tokens":72}}\ndata: [DONE]\n')

        with HTTPServer((trial.HOST, 0), Handler) as http:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                with redirect_stdout(io.StringIO()) as out:
                    trial.trial(http.server_port, 0, 1)
            finally:
                http.shutdown()
                thread.join()
        self.assertIn("Remaining 3,000 tokens", out.getvalue())
        self.assertIn("Warm TTFT", out.getvalue())
        self.assertEqual(requests[1]["messages"][-2]["content"], "Idle")
        self.assertEqual(len(requests), 2)

    @patch("inference_trial.subprocess.Popen")
    def test_unified_cli_owns_one_child(self, popen):
        popen.return_value.poll.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "exited"):
            with trial.server("llama.EXE", Path("example.gguf"), None, 4096, "Vulkan0"):
                self.fail()
        command = popen.call_args.args[0]
        self.assertEqual(command[:2], ["llama.EXE", "serve-child"])
        self.assertEqual(command[command.index("--reasoning-budget") + 1], "512")
        self.assertEqual(command[-2:], ["--device", "Vulkan0"])

    @patch("inference_trial.subprocess.Popen")
    def test_cleanup_after_failure(self, popen):
        popen.return_value.poll.return_value = None
        with patch("inference_trial.request", side_effect=ValueError("bad response")):
            with self.assertRaises(ValueError):
                with trial.server("example", Path("example.gguf"), None, 4096):
                    self.fail()
        popen.return_value.terminate.assert_called_once()
        popen.return_value.wait.assert_called_once_with(timeout=5)

    @patch("inference_trial.subprocess.Popen")
    def test_policy_error(self, popen):
        popen.return_value.poll.return_value = popen.return_value.returncode = -1058471934
        with self.assertRaisesRegex(RuntimeError, "Code Integrity"):
            with trial.server("example", Path("example.gguf"), None, 4096):
                self.fail()
