# Local inference trial

Use **Inference Trial.cmd** on Windows with Python 3.9+ to measure an initial request and a follow-up while playing or paused. The trial sends two synthetic questions to a temporary loopback server. It never connects to the game or reads your captures. It shuts down its server after the measurements. The dashboard runs independently.

1. Place a compatible [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) Windows build and its dependencies in `local/llama/` or put `llama-server.exe` on PATH. The trial also detects the Windows `llama.exe` app on PATH and uses its dedicated `serve-child` command (tested with build 13719) to avoid starting a shared service. Use a build permitted by Windows Code Integrity.
2. Put one instruction model GGUF in its own folder. Include all parts for a split model. An optional matching `mmproj*.gguf` in the same folder includes vision projector loading costs. The trial uses text only.
3. Save the absolute model folder path as one line without quotes in `local/model-dir.txt` under the repository root. Both local directories and weights are excluded from Git.
4. Double-click **Inference Trial.cmd**. For custom paths or a smaller context, run from the repository root in PowerShell with the Python launcher.

```powershell
py -3 reporter/inference_trial.py --server C:\Tools\llama\llama-server.exe --model-dir D:\Models\Gemma --context 16384
```

For multiple GPUs, check the installed backend with `llama serve --list-devices` or `llama-server --list-devices`. Select a listed device using `--device Vulkan0`, the `COI_LLAMA_DEVICE` environment variable or a single line in `local/llama-device.txt`, in that order. Without a selection, the runtime chooses.

The command-line model directory takes precedence over `COI_MODEL_DIR`, then the local file. Default requested context is 32,768 tokens in one slot. The trial reports the server's actual slot size minus each request's prompt usage and a 1,024-token reply allowance. The trial requests a 512-token reasoning limit within that allowance to leave room for visible output. Compare timings only with the same reasoning settings. This estimates space for additional input with the sample prompt. It does not establish reliable recall at that length or the maximum that fits in VRAM. The sample declares a tool with calls disabled. No tools execute.

Startup includes process creation, model loading and readiness polling. OS file caches may already be warm. TTFT measures request to first streamed text or reasoning, excluding role-only events. Visible latency excludes reasoning. Launch to first output includes startup and the slot query. Compare the warm follow-up with the initial request bearing in mind the prompts differ. Check whether the answer remembers the district was uncommissioned.

Warm means the model was already loaded. Each turn reports cached tokens, their share of the full prompt and the calculated uncached remainder when the server provides cache counts. Missing counts remain unknown. A token-limit stop preserves available timings and fails the trial before a partial answer can enter the next prompt.

**Windows cleanup limitation.** Normal exits and handled failures stop the child server. Force-killing the Python process can leave the server running and holding GPU memory. If that happens, identify the trial's child by its command line and model path in Task Manager before ending it. [Issue #24](https://github.com/kayeleven/coi-command-center/issues/24) tracks automatic cleanup before dashboard integration.
