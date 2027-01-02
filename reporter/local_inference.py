"""Shared local llama-server configuration, lifetime and streaming protocol."""
from dataclasses import dataclass
from typing import Optional
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import time

from inference_process import owned_process

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"


def discover(folder):
    files = sorted(p for p in folder.glob("*") if p.is_file() and p.suffix.lower() == ".gguf")
    vision = [p for p in files if "mmproj" in p.name.lower()]
    models = [p for p in files if p not in vision and not re.search(
        r"-(?!00001)\d{5}-of-\d{5}\.gguf$", p.name, re.I)]
    if len(models) != 1 or len(vision) > 1:
        raise ValueError(f"Expected one model GGUF and at most one mmproj GGUF in {folder}. "
                         f"Found {len(models)} models and {len(vision)} projectors.")
    return models[0], vision[0] if vision else None


class ContextFull(RuntimeError):
    """The request exceeds the context window. The server can accept a shorter one."""


def check_context(error):
    if isinstance(error, dict):
        kind = error.get("type")
        code = error.get("code")
        message = str(error.get("message", ""))
    else:
        kind = code = None
        message = str(error)
    kinds = ("exceed_context_size_error", "context_length_exceeded", "context_size_exceeded")
    if kind in kinds or code in kinds or any(phrase in message.lower() for phrase in (
        "exceeds the available context", "exceeds the context", "context window is full",
        "context size exceeded", "exceeds the maximum context", "context length exceeded",
    )):
        raise ContextFull("The conversation is too long for the model. Shorten your message "
                          "or choose New chat to start over.")


@contextmanager
def request(port, path, payload=None, timeout=180, key=None):
    conn = http.client.HTTPConnection(HOST, port, timeout=timeout)
    try:
        body = json.dumps(payload) if payload is not None else None
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        conn.request("POST" if body else "GET", path, body, headers)
        with conn.getresponse() as response:
            if response.status != 200:
                detail = response.read(4096).decode(errors="replace")
                if response.status in (400, 413):
                    try:
                        data = json.loads(detail)
                    except ValueError:
                        data = detail
                    check_context(data.get("error", data) if isinstance(data, dict) else data)
                raise RuntimeError(f"{path} HTTP {response.status}: {detail[:500]}")
            yield response
    finally:
        conn.close()


@dataclass
class Session:
    port: int
    start: float
    ready: float
    process: object


@contextmanager
def server(exe, model, projector, context, device=None, *, stop=None, key=None):
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
    command = [str(exe)]
    if Path(exe).stem.lower() == "llama":
        # The unified CLI's "serve" starts a shared router outside our lifetime.
        command.append("serve-child")
    args = command + ["--host", HOST, "--port", str(port), "-m", str(model),
                      "-c", str(context), "-np", "1", "--slots", "--jinja", "--no-webui",
                      "--reasoning-budget", "512"]
    if key:
        args.extend(["--api-key", key, "--no-context-shift"])
    if device:
        args.extend(["--device", device])
    if projector:
        args.extend(["--mmproj", str(projector)])
    start = time.perf_counter()
    with owned_process(args) as process:
        while time.perf_counter() - start < 300:
            if stop is not None and stop.is_set():
                raise InterruptedError("Model loading cancelled.")
            if process.poll() is not None:
                if process.returncode & 0xffffffff == 0xc0e90002:
                    raise RuntimeError("Windows Code Integrity blocked the runtime (0xC0E90002). "
                                       "Install a policy-approved llama build in local/llama/ or on PATH. See docs/inference-trial.md.")
                raise RuntimeError(f"llama-server exited ({process.returncode}). Check startup log above.")
            try:
                with request(port, "/health", timeout=1, key=key) as response:
                    if json.load(response).get("status") == "ok":
                        break
            except (OSError, http.client.HTTPException, RuntimeError):
                pass
            time.sleep(0.1)
        else:
            raise TimeoutError("Server not ready after five minutes.")
        ready = time.perf_counter()
        yield Session(port, start, ready, process)


@dataclass
class StreamResult:
    first: Optional[float]
    visible: Optional[float]
    used: Optional[int]
    cached: Optional[int]
    answer: str
    truncated: bool
    tool_call: bool = False


def read_stream(response, on_text=None, on_tools=None):
    tool_call = False
    truncated = False
    timings = {}
    first = visible = usage = None
    answer = []
    for line in response:
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if data == b"[DONE]":
            break
        event = json.loads(data)
        if "error" in event:
            check_context(event["error"])
            raise RuntimeError(str(event["error"]))
        usage = event.get("usage") or usage
        timings.update(event.get("timings") or {})
        for choice in event.get("choices", []):
            truncated |= choice.get("finish_reason") == "length"
            delta = choice.get("delta", {})
            if on_tools:
                tool_call |= choice.get("finish_reason") == "tool_calls"
                if delta.get("tool_calls"):
                    on_tools(delta["tool_calls"])
            content = delta.get("content") or ""
            if first is None and (content or delta.get("reasoning_content") or delta.get("reasoning")):
                first = time.perf_counter()
            if visible is None and content.strip():
                visible = time.perf_counter()
            if content and on_text:
                on_text(content)
            answer.append(content)
    else:
        raise RuntimeError("Incomplete stream. Missing [DONE].")
    usage = usage or {}
    used = usage.get("prompt_tokens")
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is None:
        cached = timings.get("cache_n")
    if not truncated and not tool_call and (visible is None or used is None):
        raise RuntimeError("Missing visible answer or prompt usage. Check reasoning budget and server build.")
    return StreamResult(first, visible, used, cached, "".join(answer).strip(), truncated, tool_call)


def configuration(model_dir=None, executable=None, device=None):
    folder = model_dir or os.getenv("COI_MODEL_DIR")
    if folder is None:
        config = ROOT / "local" / "model-dir.txt"
        if not config.is_file():
            raise ValueError("Save the model folder path in local/model-dir.txt. See docs/inference-trial.md for setup.")
        folder = Path(config.read_text(encoding="utf-8-sig").strip())
    model, projector = discover(Path(folder))
    exe = executable or ROOT / "local" / "llama" / "llama-server.exe"
    if not executable and not exe.is_file():
        exe = shutil.which("llama-server") or shutil.which("llama")
    if not exe or not Path(exe).is_file():
        raise ValueError("Place llama-server.exe and its dependencies in local/llama/ or install llama on PATH. See docs/inference-trial.md for setup.")
    device = device or os.getenv("COI_LLAMA_DEVICE")
    device_config = ROOT / "local" / "llama-device.txt"
    if device is None and device_config.is_file():
        device = device_config.read_text(encoding="utf-8-sig").strip()
    return Path(exe).absolute(), model.resolve(), projector, device
