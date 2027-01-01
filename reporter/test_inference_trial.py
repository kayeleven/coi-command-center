import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import call, patch

import inference_trial as trial
import local_inference as runtime
from inference_process import _child


class TrialTests(unittest.TestCase):
    def test_local_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with self.assertRaises(ValueError):
                runtime.discover(folder)
            model = folder / "gemma-00001-of-00002.gguf"
            model.touch()
            (folder / "gemma-00002-of-00002.gguf").touch()
            self.assertEqual(runtime.discover(folder), (model, None))
            projector = folder / "mmproj-f16.gguf"
            projector.touch()
            self.assertEqual(runtime.discover(folder), (model, projector))
            (folder / "other.gguf").touch()
            with self.assertRaises(ValueError):
                runtime.discover(folder)

    def test_missing_model_at_entry_point(self):
        with tempfile.TemporaryDirectory() as folder, patch("sys.argv", ["trial", "--model-dir", folder]):
            with self.assertRaisesRegex(ValueError, "Found 0 models"):
                trial.main()

    def test_setup_guidance_without_cli_flags(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime, "ROOT", Path(tmp)), \
                patch.dict(runtime.os.environ, {}, clear=True), patch.object(runtime.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "local/model-dir.txt") as missing:
                runtime.configuration()
            self.assertNotIn("--", str(missing.exception))
            self.assertIn("docs/inference-trial.md", str(missing.exception))
            (Path(tmp) / "model.gguf").touch()
            with self.assertRaisesRegex(ValueError, "local/llama/") as absent:
                runtime.configuration(Path(tmp))
            self.assertNotIn("--", str(absent.exception))
            self.assertIn("docs/inference-trial.md", str(absent.exception))

    @patch("local_inference.http.client.HTTPConnection")
    def test_context_http_errors(self, connection):
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        response.status = 400
        response.read.return_value = b'{"error":{"type":"exceed_context_size_error","code":400}}'
        with self.assertRaisesRegex(runtime.ContextFull, "New chat"):
            with runtime.request(1234, "/test"):
                self.fail()
        response.read.return_value = b'{"error":{"message":"invalid field"}}'
        with self.assertRaisesRegex(RuntimeError, "invalid field"):
            with runtime.request(1234, "/test"):
                self.fail()

    def test_streamed_context_error(self):
        with self.assertRaisesRegex(runtime.ContextFull, "New chat"):
            runtime.read_stream(io.BytesIO(b'data: {"error":{"code":"context_length_exceeded"}}\n'))

    def test_cache_counts(self):
        self.assertEqual(trial.cache_report(100, 0), "Cached 0 (0.0%) | Newly processed 100")
        for cached in (None, -1, 101):
            self.assertEqual(trial.cache_report(100, cached), "Cache reuse unknown")
        stream = io.BytesIO(b'data: {"choices":[{"delta":{"content":"Yes"}}],"timings":{"cache_n":25}}\n'
                            b'data: {"usage":{"prompt_tokens":100}}\ndata: [DONE]\n')
        self.assertEqual(runtime.read_stream(stream).cached, 25)

    def test_truncated_trial_stops_before_followup(self):
        for content in ("partial", ""):
            event = {"choices": [{"delta": {"reasoning_content": "thinking", "content": content},
                                  "finish_reason": "length"}]}
            stream = io.BytesIO(b"data: " + json.dumps(event).encode() +
                                b'\ndata: {"usage":{"prompt_tokens":42}}\ndata: [DONE]\n')
            with patch.object(trial, "request", side_effect=[io.BytesIO(b'[{"n_ctx":4096}]'), stream]) as req:
                with redirect_stdout(io.StringIO()) as out, self.assertRaisesRegex(RuntimeError, "truncated"):
                    trial.trial(1234, 0, 1)
                self.assertEqual(req.call_count, 2)
                self.assertIn("Initial TTFT", out.getvalue())
                self.assertNotIn("partial", out.getvalue())

    @patch("inference_process.subprocess.Popen")
    @patch("local_inference.owned_process", _child)
    def test_cleanup_timeout(self, popen):
        child = popen.return_value
        child.poll.return_value = None
        child.wait.side_effect = [subprocess.TimeoutExpired("example", 5), 0]
        with patch.object(runtime, "request", side_effect=ValueError("bad response")):
            with self.assertRaisesRegex(ValueError, "bad response"):
                with runtime.server("example", Path("example.gguf"), None, 4096):
                    self.fail()
        child.kill.assert_called_once_with()
        self.assertEqual(child.wait.call_args_list, [call(timeout=5), call()])

    def test_incomplete_stream(self):
        with self.assertRaisesRegex(RuntimeError, "Incomplete"):
            runtime.read_stream(io.BytesIO(b'data: {"choices":[]}\n'))

    def test_reasoning_is_separate_from_visible_output(self):
        stream = io.BytesIO(b'data: {"choices":[{"delta":{"role":"assistant"}}]}\n'
                            b'data: {"choices":[{"delta":{"reasoning_content":"hidden"}}]}\n'
                            b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n'
                            b'data: {"usage":{"prompt_tokens":123}}\ndata: [DONE]\n')
        with patch.object(trial.time, "perf_counter", side_effect=[1, 3]):
            self.assertEqual(runtime.read_stream(stream), runtime.StreamResult(1, 3, 123, None, "Hello", False))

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
                                 b'data: {"usage":{"prompt_tokens":72,"prompt_tokens_details":{"cached_tokens":18}}}\ndata: [DONE]\n')

        with HTTPServer((runtime.HOST, 0), Handler) as http:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                with redirect_stdout(io.StringIO()) as out:
                    trial.trial(http.server_port, 0, 1)
            finally:
                http.shutdown()
                thread.join()
        self.assertIn("Remaining 3,000 tokens", out.getvalue())
        self.assertEqual(out.getvalue().count("Cached 18 (25.0%) | Newly processed 54"), 2)
        self.assertIn("Warm TTFT", out.getvalue())
        self.assertEqual(requests[1]["messages"][-2]["content"], "Idle")
        self.assertEqual(len(requests), 2)

    @patch("local_inference.owned_process")
    def test_unified_cli_owns_one_child(self, popen):
        popen.return_value.__enter__.return_value = popen.return_value
        popen.return_value.poll.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "exited"):
            with runtime.server("llama.EXE", Path("example.gguf"), None, 4096, "Vulkan0"):
                self.fail()
        command = popen.call_args.args[0]
        self.assertEqual(command[command.index("--host") + 1], "127.0.0.1")
        self.assertEqual(command[:2], ["llama.EXE", "serve-child"])
        self.assertEqual(command[command.index("--reasoning-budget") + 1], "512")
        self.assertEqual(command[-2:], ["--device", "Vulkan0"])

    @patch("inference_process.subprocess.Popen")
    @patch("local_inference.owned_process", _child)
    def test_cleanup_after_failure(self, popen):
        popen.return_value.poll.return_value = None
        with patch("local_inference.request", side_effect=ValueError("bad response")):
            with self.assertRaises(ValueError):
                with runtime.server("example", Path("example.gguf"), None, 4096):
                    self.fail()
        popen.return_value.terminate.assert_called_once()
        popen.return_value.wait.assert_called_once_with(timeout=5)

    @patch("local_inference.owned_process")
    def test_policy_error(self, popen):
        popen.return_value.__enter__.return_value = popen.return_value
        popen.return_value.poll.return_value = popen.return_value.returncode = -1058471934
        with self.assertRaisesRegex(RuntimeError, "Code Integrity") as blocked:
            with runtime.server("example", Path("example.gguf"), None, 4096):
                self.fail()
        self.assertNotIn("--server", str(blocked.exception))
        self.assertIn("local/llama/", str(blocked.exception))
