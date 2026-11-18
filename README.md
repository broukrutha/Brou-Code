# codeagent

A small, auditable terminal coding assistant for **open models**. You describe a change in plain
language. It finds the code, proposes a patch, shows you the diff, applies it only if you approve
and the file hasn't changed, runs your tests in an isolated runner, and reports **verified** only
when the test runner returns exit code 0.

* Python 3.11+, standard library only (pytest for tests). One file holds the control loop: [`codeagent/agent.py`](codeagent/agent.py).
* One OpenAI-compatible adapter for Ollama, llama.cpp `llama-server`, llama-cpp-python, vLLM, or any hosted endpoint.
* Local by default. Repository content goes to a non-loopback endpoint only with `--allow-remote`. It never falls back silently.

Design notes and the reference-behaviour table: [`docs/research.md`](docs/research.md).
Measured results: [`docs/benchmark.md`](docs/benchmark.md). A real end-to-end trace: [`docs/demo-trace.md`](docs/demo-trace.md).

## Status (measured 2026-11-18)

| | |
|---|---|
| Tested model / runtime | Qwen3-4B-Instruct-2507, GGUF Q4_K_M (unsloth build, 2.50 GB, sha256 `3605803b…c67e597`), llama-cpp-python 0.3.16 server, 16k context, CPU only (4 vCPU) |
| `codeagent doctor` | all checks pass: tool call 8 s; throwaway edit verified in 45 s, 5 calls |
| Benchmark (13 tasks, 7 held out, 1 trial each) | **6/13 pass** with `edit_format = "blocks"` (held-out 4/7) vs 2/13 for the JSON-edit baseline (held-out 1/7) |
| Speed on CPU | ~6 tok/s decode, ~50 tok/s prompt eval; a successful task takes 1.5–4 min |
| Not tested here | Ollama (its registry is unreachable from the build sandbox), Podman runner (no container runtime in the sandbox), the remote Qwen3-Coder-30B-A3B profile (no GPU endpoint) |

The 4B model is good enough for small, well-localised fixes. It often stops after the first plausible patch
(see the hidden acceptance failure in [the demo trace](docs/demo-trace.md)), so **review the diff**; "verified"
means *your* tests pass, not that the change is complete.

## Quick start (Windows, PowerShell)

```powershell
# 1. Install the tool (Python 3.11+ and Git required)
git clone <this repo> codeagent; cd codeagent
py -m pip install -e .

# 2. Local model with Ollama (CPU is fine; ~2.5 GB download)
winget install Ollama.Ollama
ollama pull qwen3:4b-instruct-2507-q4_K_M
[Environment]::SetEnvironmentVariable("OLLAMA_CONTEXT_LENGTH", "16384", "User")   # then restart Ollama

# 3. Configuration lives outside your repositories
mkdir $env:USERPROFILE\.codeagent -Force
copy examples\config.example.toml $env:USERPROFILE\.codeagent\config.toml

# 4. Isolated test runner (tests execute repository code)
podman machine init; podman machine start          # once
podman build -t localhost/codeagent-runner:py312 runner\

# 5. Check that everything works: endpoint, model identity, one tool call, one real edit
codeagent doctor

# 6. Try the discount example (fixture repo with a real bug and no filename in the prompt)
codeagent fixture shop $env:TEMP\shop-demo
cd $env:TEMP\shop-demo
codeagent run "Fix the discount calculation so a zero-percent discount preserves the original price. Add a regression test and run the relevant tests."
```

If you have no Podman, opt in to running tests directly with `--runner local`. They still get a
timeout, bounded output, and an environment with secret-looking variables removed, but not a sandbox.

Using llama.cpp instead of Ollama (this is the configuration that was benchmarked; same GGUF file):

```powershell
llama-server -m Qwen3-4B-Instruct-2507-Q4_K_M.gguf -c 16384 --port 8080 --jinja
codeagent run "..." --profile llamacpp
```

Remote GPU endpoint (vLLM serving Qwen3-Coder-30B-A3B-Instruct). The URL and key come from environment variables, never from files in the repo:

```powershell
$env:CODEAGENT_REMOTE_BASE_URL = "https://your-gpu-host:8000/v1"
$env:CODEAGENT_REMOTE_API_KEY  = "<key>"
codeagent doctor --profile remote --allow-remote
codeagent run "..." --profile remote --allow-remote
```

## Web UI

```powershell
codeagent ui                                   # opens http://127.0.0.1:8765 in your browser
codeagent ui --repo C:\src\my-project --profile local --runner podman
```

Pick a demo repository or type a folder path, describe the change, and press **Run task**. Each proposed
edit appears as a diff with **Apply / Reject / Stop run** (keys `y` / `n`). The page shows the steps live,
then the tests that ran, token usage and the final diff. It drives the same controller as `codeagent run`:
the same path checks, hash-checked writes, and test-verified finish. The server listens on 127.0.0.1
only and rejects requests without the page's per-launch token.

![Reviewing a proposed edit](docs/img/ui-review.png)

![Result after approval](docs/img/ui-result.png)

## Commands

| Command | What it does |
|---|---|
| `codeagent run "<task>" [--repo DIR] [--profile P] [--yes] [--runner podman\|local]` | Run a task. Asks `[y]es/[n]o/[q]uit` for every patch unless `--yes`. |
| `codeagent resume [SESSION]` | Continue the latest (or a given) interrupted session for `--repo`. Re-checks the tree first. |
| `codeagent ui [--repo DIR] [--profile P] [--port 8765]` | Local web UI: run a task, review and approve diffs in the browser, see tests and usage. |
| `codeagent doctor [--profile P]` | Connectivity, model identity, one structured tool call, one real edit on a throwaway repo. |
| `codeagent sessions` | List recent sessions (`~/.codeagent/sessions`, or `$env:CODEAGENT_HOME`). |
| `codeagent fixture shop DIR` | Create a fixture repo (`shop`, `textkit`, `todo`) with a git commit. |
| `codeagent bench --profile P --variant baseline,blocks [--split heldout]` | Benchmark harness (13 tasks, hidden acceptance tests). |

Exit code: `0` = verified, `1` = not verified (the reason is printed), `2` = configuration error.

## How it works

```
INSPECT ─► MODEL ─► propose_patch ─► PROPOSED_EDIT ─► AWAIT_APPROVAL ─► APPLY ─┐
   │         ▲  └──► search/read/list/diff ───────────────────────────────────┤
   │         │  └──► run_tests ─► EXECUTE ──(exit code + bounded excerpt)──────┤
   │         └────────────────────────────────────────────────────────────────┘
   └ git status, file list    finish ─► VERIFY (controller runs full suite) ─► COMPLETE | back to MODEL
```

* **The model proposes, the controller decides.** Each turn the model returns one typed tool call (`list_files`, `search_text`, `read_file`, `propose_patch`, `show_diff`, `run_tests`, `finish`). Every call is schema-validated. Invalid output gets an error message back and counts against a budget.
* **Edits** are search/replace pairs (JSON, or SEARCH/REPLACE text blocks with `edit_format = "blocks"`). Before showing the diff, the controller checks that each `old` text is unique, the path is inside the repo (after resolving symlinks), `.git` isn't touched, the model has read the current version of the file, and the result still compiles (Python).
* **Applying** happens only if the file still has the same SHA-256 it had when the patch was proposed. The write is atomic (temp file + fsync + rename). The intent goes into the journal *before* the bytes change, so a crash can never cause a double apply. CRLF files keep CRLF.
* **Verification**: the model chooses only a test *target*. The command comes from your config, never from the repository. `finish` triggers a full-suite run by the controller. A model saying "tests pass" counts for nothing.
* **Stops** on verified, `q` at approval or Ctrl+C, budgets (model calls, tokens, wall clock, failing runs after edits, consecutive invalid actions), or the same action repeated 3 times on an unchanged tree.
* **Your edits are safe.** Pre-existing dirty files are listed to the model as "do not revert" and never touched unless a patch matches them exactly. The final diff is computed against the content the session first saw, so your own uncommitted work never appears as the agent's change.
* **Resume**: the session state (`state.json`) and trace (`trace.jsonl`) are saved after every step. On resume, the controller compares half-applied patches against disk hashes, makes the model re-read files that changed while it was away, and discards earlier test passes if the tree changed.

## Model sizing on the target laptop (i7-1255U, 16 GB, no discrete GPU)

| | Qwen3-4B-Instruct-2507 Q4_K_M (local, **tested**) | Qwen3-Coder-30B-A3B-Instruct Q4_K_M |
|---|---|---|
| License | Apache-2.0 | Apache-2.0 |
| Weights file | 2.50 GB (measured, sha256 `3605803b…`) | 18.56 GB (measured from registry manifest) |
| KV cache per token (f16) | 144 KiB (36 layers × 8 KV heads × 128 × 2 × 2 B), 16k ctx = 2.25 GiB (measured) | 96 KiB (48 layers × 4 KV heads), 16k ctx = 1.5 GiB |
| Compute buffers | ≈1.1 GiB (measured, batch 512) | ≈1 GiB |
| Total at 16k ctx | ≈ 5.9 GB | ≈ 21 GB → **does not fit in 16 GB** |
| Left for Windows (~4 GB), VS Code (~1.5 GB), Podman VM (~1–2 GB) | ≈ 3–5 GB headroom | none |

Having only 3B *active* parameters makes the MoE fast per token, but all 30B parameters must still
be resident. On this laptop the 30B is a remote-only option (for example one 48 GB GPU with
`Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8` on vLLM, or a 24 GB GPU with the Q4_K_M GGUF and ≤32k context).
Cap the Podman/WSL VM with `%USERPROFILE%\.wslconfig` → `[wsl2] memory=4GB`.

## Development

```powershell
py -m pip install -e .[dev]
py -m pytest -q                       # unit + integration tests (scripted provider, no model needed)
codeagent bench --profile oracle      # harness self-test: replays reference solutions, all must pass
```

The integration tests drive the real controller, workspace and test runner with a
deterministic scripted "model". They check behaviour, not model quality: malformed output, a stale patch,
an unrelated dirty file, cancellation and resume, a crash after write, a failing test followed by a repair,
budget exhaustion, and repeated actions.
