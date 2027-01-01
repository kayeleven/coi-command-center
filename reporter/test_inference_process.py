"""Exercise real process ownership with a synthetic loopback listener."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import venv
from unittest.mock import patch

from inference_process import owned_process

HERE = Path(__file__).resolve()


def listener(marker, phase):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        if phase == "ready":
            sock.listen()
        marker.with_suffix(".tmp").write_text(str(sock.getsockname()[1]))
        marker.with_suffix(".tmp").replace(marker)
        time.sleep(30)


def delayed_owner(marker, phase):
    import windows_job
    assign = windows_job.assign

    def delayed_assign(job, process):
        # Allow a venv redirector enough time to spawn outside the job.
        time.sleep(0.3)
        assign(job, process)

    with patch("windows_job.assign", delayed_assign):
        with owned_process([sys.executable, str(HERE), "listen", str(marker), "ready"]) as child:
            for _ in range(200):
                if marker.exists():
                    if phase == "abrupt":
                        os._exit(0)  # Bypass context cleanup in this test owner only.
                    return
                if child.poll() is not None:
                    break
                time.sleep(0.05)
            raise RuntimeError("Delayed listener never became ready")


def owner(marker, phase):
    with owned_process([sys.executable, str(HERE), "listen", str(marker), phase]):
        time.sleep(30)


@unittest.skipUnless(os.name == "nt", "Windows job object lifecycle")
class WindowsOwnershipTests(unittest.TestCase):
    def wait_port(self, marker, process):
        for _ in range(200):
            if marker.exists():
                return int(marker.read_text())
            self.assertIsNone(process.poll(), "Server exited before binding")
            time.sleep(0.05)
        self.fail("Listener did not bind")

    def check_released(self, port):
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            for _ in range(100):
                try:
                    sock.bind(("127.0.0.1", port))
                    return
                except OSError:
                    time.sleep(0.05)
        self.fail("Owned listener still bound")

    def test_delayed_assignment_in_windows_venv(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder) / "test venv"
            venv.EnvBuilder(with_pip=False, symlinks=False).create(env)
            python = env / "Scripts" / "python.exe"
            for phase in ("normal", "abrupt"):
                with self.subTest(phase=phase):
                    marker = Path(folder) / phase
                    subprocess.run([str(python), str(HERE), "delayed", str(marker), phase],
                                   check=True, timeout=20)
                    self.check_released(int(marker.read_text()))

    def test_missing_executable_reports_one_line(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = str(Path(folder) / "missing-server.exe")
            result = subprocess.run([sys.executable, "-I", "-S", str(HERE.with_name("inference_process.py")),
                                     missing], input=b"1", capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(result.stderr.splitlines()), 1)
        self.assertIn(b"missing-server.exe", result.stderr)
        self.assertIn(b"WinError 2", result.stderr)

    def test_job_assignment_failure_blocks_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "unexpected"
            with patch("windows_job.assign", side_effect=PermissionError("job rejected")):
                with self.assertRaisesRegex(PermissionError, "job rejected"):
                    with owned_process([sys.executable, str(HERE), "listen", str(marker), "ready"]):
                        self.fail()
            self.assertFalse(marker.exists())

    def test_normal_and_failed_launch(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "normal"
            with owned_process([sys.executable, str(HERE), "listen", str(marker), "ready"]) as child:
                port = self.wait_port(marker, child)
            self.check_released(port)
            with owned_process([sys.executable, "-c", "raise SystemExit(17)"]) as failed:
                self.assertEqual(failed.wait(timeout=10), 17)

    def test_force_stop_is_scoped_to_owner(self):
        with tempfile.TemporaryDirectory() as folder:
            sentinel = Path(folder) / "unrelated"
            with owned_process([sys.executable, str(HERE), "listen", str(sentinel), "ready"]) as other:
                other_port = self.wait_port(sentinel, other)
                for phase in ("starting", "ready"):
                    with self.subTest(phase=phase):
                        marker = Path(folder) / phase
                        with subprocess.Popen([sys.executable, str(HERE), "owner", str(marker), phase]) as parent:
                            try:
                                port = self.wait_port(marker, parent)
                            finally:
                                parent.kill()
                                parent.wait(timeout=5)
                        self.check_released(port)
                        with socket.create_connection(("127.0.0.1", other_port), timeout=2):
                            self.assertIsNone(other.poll())


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "delayed":
        delayed_owner(Path(sys.argv[2]), sys.argv[3])
    elif len(sys.argv) == 4 and sys.argv[1] in ("listen", "owner"):
        target = listener if sys.argv[1] == "listen" else owner
        target(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
