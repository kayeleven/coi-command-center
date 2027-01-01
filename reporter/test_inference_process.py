"""Exercise real process ownership with a synthetic loopback listener."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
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
    if len(sys.argv) == 4 and sys.argv[1] in ("listen", "owner"):
        target = listener if sys.argv[1] == "listen" else owner
        target(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
