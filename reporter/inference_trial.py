"""Standalone local inference measurements. No game connection or saved prompts."""
import argparse
import http.client
import json
from pathlib import Path
import sys
import time

from local_inference import configuration, read_stream, request, server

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


def cache_report(used, cached):
    if type(cached) is not int or not 0 <= cached <= used:
        return "Cache reuse unknown"
    ratio = f"{cached / used:.1%}" if used else "n/a"
    return f"Cached {cached:,} ({ratio}) | Newly processed {used-cached:,}"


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
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--server", type=Path)
    parser.add_argument("--device")
    parser.add_argument("--context", type=int, default=32768)
    args = parser.parse_args()
    if args.context <= RESERVE:
        parser.error("Context must exceed the reply reserve.")
    exe, model, projector, device = configuration(args.model_dir, args.server, args.device)
    print(f"Device {device or 'auto'} | Model {model.name} | Projector {projector.name if projector else 'none'} "
          f"| Requested context {args.context:,}", flush=True)
    with server(exe, model, projector, args.context, device) as session:
        trial(session.port, session.start, session.ready)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, http.client.HTTPException, KeyError, IndexError) as exc:
        sys.exit(f"Trial failed: {exc}")
