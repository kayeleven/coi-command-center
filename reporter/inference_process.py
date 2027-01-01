"""Own one inference process tree without touching other local servers."""
from contextlib import contextmanager
import os
import subprocess
import sys


@contextmanager
def _child(args, **kwargs):
    process = subprocess.Popen(args, **kwargs)
    try:
        yield process
    finally:
        if process.stdin:
            process.stdin.close()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@contextmanager
def owned_process(args):
    if os.name != "nt":
        with _child(args) as process:
            yield process
        return

    # A parent killed between Popen and job assignment must never orphan
    # a model. Start only a small interpreter until ownership is confirmed.
    # EOF before the single start byte means the owner disappeared.
    from windows_job import kill_on_close
    # A Windows venv redirector can spawn the real interpreter before
    # assignment. Put the interpreter that reads the gate in the job directly.
    interpreter = getattr(sys, "_base_executable", None) or sys.executable
    with _child([interpreter, "-I", "-S", os.path.abspath(__file__), *args],
                stdin=subprocess.PIPE) as gate:
        with kill_on_close(gate.pid):
            gate.stdin.write(b"1")
            gate.stdin.close()
            yield gate


if __name__ == "__main__":
    if sys.stdin.buffer.read(1) == b"1":
        # Preserve the full Windows exit status, including policy errors.
        import ctypes
        try:
            code = subprocess.call(sys.argv[1:], stdin=subprocess.DEVNULL)
        except OSError as exc:
            sys.exit(f"Could not start {sys.argv[1]}: {exc}")
        ctypes.windll.kernel32.ExitProcess(ctypes.c_uint(code))
