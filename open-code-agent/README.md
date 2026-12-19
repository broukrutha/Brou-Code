# BrouCode

[Open the hosted studio](https://codeagent-trial-studio.tastyjasmine1.chatgpt.site) · [Visual project guide](BROUCODE.md) · [Capabilities and live evaluation](CAPABILITIES.md)

Open the separate local interface with `py -3 broucode.py` from this directory on Windows. Select **Code chat** to talk to your local Qwen model or a browser model, **Repository trial** for a model-assisted change or **Starter preview** for a browser prototype.

## Terminal assistant

A terminal coding assistant for small Git repositories. Ask for a change, inspect a unified diff, approve it, and see the isolated test result. The application uses Python 3.11+ and Git. Runtime Python dependencies are all in the standard library. The editable install provides the `codeagent` command.

## Run the discount example in PowerShell

Install Git, Python 3.11+ and Podman Desktop. Start the Podman machine. If this is the first use of Podman, run `podman machine init` followed by `podman machine start`. The Python image must be pulled once.

```powershell
git clone --branch feature/open-code-agent https://github.com/broukrutha/BrouCode.git
Set-Location git/open-code-agent
py -3 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install -e .
$agent = (Resolve-Path .\.venv\Scripts\codeagent.exe).Path
podman pull docker.io/library/python:3.11-alpine
$demo = Join-Path $env:TEMP ("discount-" + [guid]::NewGuid())
Copy-Item -Recurse .\demo $demo
Push-Location $demo
git init -q
git add .
git -c user.name=Demo -c user.email=demo@example.invalid commit -qm "Initial discount fixture"
$task = 'Fix the discount calculation so a zero-percent discount preserves the original price. Add a regression test and run the relevant tests.'
& $agent run $task --profile fixture
Pop-Location
```

The fixture profile scripts two edit proposals and pauses for approval each time. The first converts a Decimal to float. The test runner catches the precision and type regression. The second patch returns the original Decimal. Approving both exercises discovery, reads, diffs, a failed test, repair and verification. Copy a **fresh demo** for each new attempt.

## Run with a real model

Install and start Ollama on Windows. Use a fresh copy of the demo with its initial Git commit and run the following in its root. Local uses only the loopback Ollama endpoint, disables HTTP proxies and rejects redirects. For a repeatable context size set `OLLAMA_CONTEXT_LENGTH=4096` in Ollama's server environment before restarting it.

```powershell
ollama pull qwen2.5-coder:7b-instruct-q4_K_M
& $agent doctor --profile local
& $agent run $task --profile local
& $agent ask 'Which file defines the discount calculation?' --profile local
```

Doctor lists server-advertised models, checks the configured identity, and requests three actual read/edit pairs on a disposable file. A failed probe exits nonzero and reports which stage succeeded. Every edit run prints a session path. To resume, use `& $agent resume 'FULL_SESSION_PATH' --profile local` from the original repo root. Sessions store prompts, source excerpts and diffs under your user profile in `.codeagent/sessions`.

**Local candidate.** Qwen2.5-Coder-7B-Instruct, Apache 2.0, Ollama Q4_K_M, tag digest prefix dae161e27b0e, 4.7 GB download. Ollama lists tool support. Actual structured-edit reliability, throughput, and peak memory on the i7-1255U remain unmeasured. Start with a 4K context. A planning budget of 4.7 GB weights plus roughly 1–3 GB for context, scratch buffers, and serving overhead leaves about 8–10 GB of a nominal 16 GB for Windows, VS Code, Podman and other apps. Check actual working set and paging during doctor. [Model card](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct) · [Ollama tag](https://ollama.com/library/qwen2.5-coder:7b-instruct-q4_K_M)

**Remote candidate.** Qwen3-Coder-30B-A3B-Instruct is Apache 2.0, with a model-specific tool-call format. Select a server configured with the appropriate chat template and parser. Its 30B total parameters alone imply about 15 GB of raw weights at four bits, before quantization metadata, context cache and runtime overhead. Three billion active parameters per token reduce compute. Use a GPU-backed endpoint for this profile. [Model card](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct)

```powershell
$env:CODEAGENT_URL = Read-Host 'HTTPS endpoint including /v1'
$env:CODEAGENT_MODEL = Read-Host 'Exact served model ID'
# Set CODEAGENT_KEY in this process via your credential manager if required.
& $agent doctor --profile remote
& $agent run $task --profile remote
```

Only explicitly selecting remote sends task and repository excerpts to the configured endpoint. `config.example.ps1` lists configuration variables. The inference adapter expects OpenAI-compatible model listing and chat completions. It supports native function calls and an optional JSON Schema action format (`CODEAGENT_TOOL_FORMAT=json`) for runtimes with constrained decoding.

## Controller and runner

Read `codeagent/agent.py` for the single-agent loop and `codeagent/models.py` for tool schemas. Existing source and test files can be edited using unique literal anchors. Each file must have been read at its current hash. Patches preserve newline style, and pending approvals include the exact proposed changes. The CLI acquires an OS-released per-workspace lock. It checks the current supported file snapshot before applying edits and reconciles partial writes using before/after bytes. Review unexpected workspace changes and start a new session. Avoid simultaneous external editors writing the same file during the final replacement.

The scope is Git-tracked and non-ignored text files with supported source/document extensions. The controller excludes hidden paths, symlinks and files over 96 KB. It scans up to 5,000 files and 32 MB. It records Git status before starting. Search results, line ranges, prompt history, tool responses, model calls, test output and repair attempts are bounded. The OS runner receives a disposable read-only source copy and no network. It captures the exit code and retains an 8 KB output tail, with at most 5,000 characters returned to the model.

Python verification uses standard-library unittest discovery. For dependency-free Java, add a root-level `TestMain.java` with a main method that exercises assertions, pull `docker.io/library/eclipse-temurin:21-jdk`, and request that test target. The runner compiles source with annotation processing disabled and runs `TestMain` with assertions enabled. Maven, Gradle, pip installs inside tests and arbitrary shell commands are outside the current tool set. Linux also supports Bubblewrap with unprivileged user/network namespaces, util-linux and a system Python. This runner was exercised on Linux. The Podman/PowerShell route requires validation on Windows.

## Reference behavior and design

Evidence in this table comes from public documentation and source inspection. The acceptance observations come from this implementation.

| User-visible behavior | Source or observation | Our design | Acceptance test |
|---|---|---|---|
| Find code with no filename | Claude documents context gathering through search and file reads. Aider ranks symbols into a token-budgeted repository map. | Start with text search, then read bounded line ranges. Use a flat scan until a larger repo demonstrates a bottleneck. | Discount trace discovers pricing.py from the word “discount”. |
| Review before changing files | Claude documents permission rules for tool use. | Controller validates exact anchors, shows a unified diff, and checks bytes after approval. | Cancel and change-during-review tests. |
| Use failed tests as feedback | Claude documents a gather/action/verify loop. | Capture actual exit code and output, return a bounded excerpt, then ask for a repair. | Float patch fails and Decimal-preserving patch passes. |
| Resume work after interruption | Claude documents resumable sessions and context limits. | Save phase, approvals, pre/post images, hashes and model identity. Recheck HEAD and supported workspace files before continuing. | Interrupt after first file write and resume without adding the test twice. |

Sources: [Claude Code loop and context](https://code.claude.com/docs/en/how-claude-code-works), [permissions](https://code.claude.com/docs/en/permissions), [sessions](https://code.claude.com/docs/en/sessions), [Aider repository map](https://aider.chat/docs/repomap.html), [Aider source](https://github.com/Aider-AI/aider/blob/main/aider/repomap.py).

## Tests and benchmarks

From the installed project directory, after pulling both runner images:

```powershell
& $python -m unittest discover -s tests -v
& $python bench/run.py --variant paired --trials 3 --output results/repeat.json
& $python bench/run.py --profile local --variant paired --trials 3 --output results/live.json --traces results/live-traces
```

The harness supplies scripted actions only in the fixture profile. Local/remote profiles use the same task text and call the selected endpoint. Only disposable benchmark repos are auto-approved. Each run rebuilds a clean fixture tree, with stable commit dates. The external harness keeps expected outputs and acceptance probes outside that repo. Fix tasks receive additional boundary checks, test additions must kill a mutant, and navigation tasks must name the expected file. Four tasks were reserved from the initial development run. The paired experiment alternates variant order between trials. A stopwatch includes independent verification and excludes initial repo setup. Per-task rows include variant, trial, source tree, acceptance outcome, duration, test time, tool calls, repairs, repeated reads, timeouts and reported tokens. Missing usage is null.

Results are in [BENCHMARK.md](BENCHMARK.md). The [recorded session](results/discount-trace.json) contains the request, tool arguments, actual file reads, both reviewed diffs, approval events, exit codes and timings. Model usage is empty for the fixture. Its location field is redacted.

## Ponytail

The repository has the project-scoped Ponytail skill in `.agents/skills/ponytail` at the Git root. It is an instruction file with an MIT license and requires no compilation. This project uses its preference for a small complete implementation and standard-library dependencies. Upstream revision: [96608e0](https://github.com/DietrichGebert/ponytail/tree/96608e078b2d5ea607c5c3b8b5a54d1c1fba6846/skills/ponytail). The coding assistant's own system prompt is in models.py.

## Startup pilot: retry-safe bookings

Run a real booking-persistence ticket with an operator-owned acceptance suite and export a review receipt. In PowerShell, run `./pilot.ps1` for the known-good replay or `./pilot.ps1 -ProfileName local` to evaluate your model. The `codeagent trial` command uses a disposable copy and exports a patch only after verification. Three completed live Qwen 7B attempts failed to solve this ticket. The pilot includes the exact PowerShell commands, a pinned source revision, seven product checks and repeated results. [Pilot guide](PILOT.md)
