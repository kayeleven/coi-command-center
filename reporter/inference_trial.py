"""Standalone local inference measurements. No game connection or saved prompts."""
import argparse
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
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
RESERVE = 1024
MESSAGES = [
    {"role": "system", "content": "You are a peer engineer. Separate evidence from hypotheses. "
     "Never infer delivery from island totals. Answer in one sentence."},
    {"role": "user", "content": "I built the central sorting district but haven't commissioned it. "
     "Synthetic island brief C42. Gravel produced in the last two complete months: 80, 120. "
     "Current partial month: 20. Can the new district explain the improvement?"},
]
TOOLS = [{"type": "function", "function": {
    "name": "investigate_product", "description": "Inspect a product at this capture.",
    "parameters": {"type": "object", "properties": {"product": {"type": "string"}},
                   "required": ["product"]}}}]


def discover(folder):
    files = sorted(p for p in folder.glob("*") if p.is_file() and p.suffix.lower() == ".gguf")
    vision = [p for p in files if "mmproj" in p.name.lower()]
    models = [p for p in files if p not in vision and not re.search(
        r"-(?!00001)\d{5}-of-\d{5}\.gguf$", p.name, re.I)]
    if len(models) != 1 or len(vision) > 1:
        raise ValueError(f"Expected one model GGUF and at most one mmproj GGUF in {folder}. "
                         f"Found {len(models)} models and {len(vision)} projectors.")
    return models[0], vision[0] if vision else None


@contextmanager
def request(port, path, payload=None, timeout=180):
    conn = http.client.HTTPConnection(HOST, port, timeout=timeout)
    try:
        body = json.dumps(payload) if payload is not None else None
        conn.request("POST" if body else "GET", path, body, {"Content-Type": "application/json"})
        with conn.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"{path} HTTP {response.status}: "
                                   + response.read(500).decode(errors="replace"))
            yield response
    finally:
        conn.close()


@contextmanager
def server(exe, model, projector, context, device=None):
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
    if device:
        args.extend(["--device", device])
    if projector:
        args.extend(["--mmproj", str(projector)])
    start = time.perf_counter()
    process = subprocess.Popen(args)
    try:
        while time.perf_counter() - start < 300:
            if process.poll() is not None:
                if process.returncode & 0xffffffff == 0xc0e90002:
                    raise RuntimeError("Windows Code Integrity blocked the runtime (0xC0E90002). "
                                       "Use --server with a policy-approved build.")
                raise RuntimeError(f"llama-server exited ({process.returncode}). Check startup log above.")
            try:
                with request(port, "/health", timeout=1) as response:
                    if json.load(response).get("status") == "ok":
                        break
            except (OSError, http.client.HTTPException, RuntimeError):
                pass
            time.sleep(0.1)
        else:
            raise TimeoutError("Server not ready after five minutes.")
        ready = time.perf_counter()
        yield port, start, ready
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


@dataclass
class StreamResult:
    first: Optional[float]
    visible: Optional[float]
    used: Optional[int]
    cached: Optional[int]
    answer: str
    truncated: bool


def cache_report(used, cached):
    if type(cached) is not int or not 0 <= cached <= used:
        return "Cache reuse unknown"
    ratio = f"{cached / used:.1%}" if used else "n/a"
    return f"Cached {cached:,} ({ratio}) | Newly processed {used-cached:,}"


def read_stream(response):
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
            raise RuntimeError(str(event["error"]))
        usage = event.get("usage") or usage
        timings.update(event.get("timings") or {})
        for choice in event.get("choices", []):
            truncated |= choice.get("finish_reason") == "length"
            delta = choice.get("delta", {})
            content = delta.get("content") or ""
            if first is None and (content or delta.get("reasoning_content") or delta.get("reasoning")):
                first = time.perf_counter()
            if visible is None and content.strip():
                visible = time.perf_counter()
            answer.append(content)
    else:
        raise RuntimeError("Incomplete stream. Missing [DONE].")
    usage = usage or {}
    used = usage.get("prompt_tokens")
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is None:
        cached = timings.get("cache_n")
    if not truncated and (visible is None or used is None):
        raise RuntimeError("Missing visible answer or prompt usage. Check reasoning budget and server build.")
    return StreamResult(first, visible, used, cached, "".join(answer).strip(), truncated)


def elapsed(timestamp, origin):
    return "unavailable" if timestamp is None else f"{timestamp-origin:.2f}s"


def trial(port, start, ready):
    with request(port, "/slots") as response:
        capacity = json.load(response)[0]["n_ctx"]
    print(f"Startup to ready {ready-start:.2f}s | Single slot {capacity:,} tokens", flush=True)
    messages = MESSAGES.copy()
    for label in ("Initial", "Warm"):
        payload = dict(messages=messages, stream=True, stream_options={"include_usage": True},
                       tools=TOOLS, tool_choice="none", max_tokens=RESERVE, temperature=0)
        sent = time.perf_counter()
        with request(port, "/v1/chat/completions", payload) as response:
            result = read_stream(response)
        print(f"{label} TTFT {elapsed(result.first, sent)} | "
              f"Visible answer starts {elapsed(result.visible, sent)}")
        if label == "Initial":
            print(f"Launch to first output {elapsed(result.first, start)}")
        used = result.used
        if used is not None:
            print(f"Prompt {used:,} | Reply reserve {RESERVE:,} | Remaining {capacity-used-RESERVE:,} tokens")
            print(cache_report(used, result.cached))
        if result.truncated:
            raise RuntimeError(f"{label} answer truncated at token limit. Trial incomplete.")
        print(result.answer, flush=True)
        messages.extend([{"role": "assistant", "content": result.answer},
                         {"role": "user", "content": "What did I say about commissioning?"}])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=os.getenv("COI_MODEL_DIR"))
    parser.add_argument("--server", type=Path)
    parser.add_argument("--device", default=os.getenv("COI_LLAMA_DEVICE"))
    parser.add_argument("--context", type=int, default=32768)
    args = parser.parse_args()
    if args.context <= RESERVE:
        parser.error("Context must exceed the reply reserve.")
    folder = args.model_dir
    if folder is None:
        config = ROOT / "local" / "model-dir.txt"
        if not config.is_file():
            parser.error("Supply --model-dir or set local/model-dir.txt.")
        folder = Path(config.read_text(encoding="utf-8-sig").strip())
    model, projector = discover(folder)
    exe = args.server or ROOT / "local" / "llama" / "llama-server.exe"
    if not args.server and not exe.is_file():
        exe = shutil.which("llama-server") or shutil.which("llama")
    if not exe or not Path(exe).is_file():
        parser.error("Supply --server with the path to llama-server or llama.")
    device_config = ROOT / "local" / "llama-device.txt"
    if args.device is None and device_config.is_file():
        args.device = device_config.read_text(encoding="utf-8-sig").strip()
    print(f"Device {args.device or 'auto'} | Model {model.name} | Projector {projector.name if projector else 'none'} "
          f"| Requested context {args.context:,}", flush=True)
    with server(Path(exe).absolute(), model.resolve(), projector, args.context, args.device) as session:
        trial(*session)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, http.client.HTTPException, KeyError, IndexError) as exc:
        sys.exit(f"Trial failed: {exc}")
