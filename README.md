# BrouCode

**An agent for code, research and websites that runs on your own computer with free, open AI models.**
Describe a change, ask a question or describe a site in plain words. BrouCode finds the code (or the sources), shows
you every diff before it touches a file, cites where its answers come from, and only says *done* when the checks pass.

![BrouCode home screen](docs/img/home.jpg)

* **Private by default.** A local model (Ollama or llama.cpp) means your code never leaves your PC. Remote models need an explicit `--allow-remote`.
* **You stay in control.** Every edit and every command waits for your OK (Ask, Auto-accept or read-only Plan mode), edits are written only if the file hasn't changed, and **Undo all changes** is one click away.
* **Research with sources.** Research mode searches the web, reads the pages and answers with numbered citations you
  can click, like an answer engine. Your search engine sees the queries; nothing else leaves your PC.
* **Websites and new projects.** **+ New project** (or `broucode new my-site`) makes a fresh folder with git; `/website`
  builds the pages; the **Preview** panel shows the live site, sandboxed; with no test suite BrouCode checks every link
  and asset instead.
* **Connectors with sign-in.** A catalog of 12 MCP servers (GitHub, Notion, Linear, Sentry, Playwright, Context7, …),
  local or remote. Remote ones use an API token or **OAuth 2.1 sign-in in your browser**; tokens stay in your BrouCode
  folder, readable only by you, and are never shown again.
* **Skills built in.** 36 expert playbooks covering the most-used agent skill categories (TDD, systematic debugging, plans, verification before completion, code review, frontend design, API design, migrations, build-app, …), plus your own in `.broucode/skills/`. Existing Claude Code skills folders work as they are.
* **Builds big things in verified steps.** `broucode build "a photo-sharing backend with follows and a feed"` plans milestones, then builds and tests them one at a time, stopping at the first one that fails.
* **Measured on 1,114 tasks.** BrouCode-1K: bug reports and features on Instagram-, Spotify- and Amazon-style apps, every task proven solvable end to end ([details](docs/benchmark-1k.md)).
* **Proof, not promises.** *Verified* comes from your test runner's exit code, never from the model's say-so. With `prove_fix = true`, a bug fix also needs a test that fails on the old code and passes on the new.
* **Clean by default, playful if you want.** The web app's default *Studio* look is calm and professional: one accent colour, clear type, nothing flashing. Prefer something louder? Switch to *Mixtape* (sidebar → Appearance, or `/theme`): retro sunset styling with BrouCode's pixel mascot in "deal with it" shades, a spinning record and a *VERIFIED* stamp. The terminal greets you with the mascot either way, like Claude Code's welcome screen.
* **Small and readable.** Python 3.11+ standard library only. The whole control loop is one file: [`broucode/agent.py`](broucode/agent.py).

**New here? Read the visual guide: [docs/GUIDE.md](docs/GUIDE.md)** (5 minutes, diagrams, no jargon).

## Quick start (Windows, PowerShell)

```powershell
git clone <this repo> broucode; cd broucode
py -m pip install -e .

winget install Ollama.Ollama
ollama pull qwen3:4b-instruct-2507-q4_K_M
[Environment]::SetEnvironmentVariable("OLLAMA_CONTEXT_LENGTH", "16384", "User")   # then restart Ollama

mkdir $env:USERPROFILE\.broucode -Force
copy examples\config.example.toml $env:USERPROFILE\.broucode\config.toml

podman machine init; podman machine start                  # optional: sandbox for tests
podman build -t localhost/broucode-runner:py312 runner\

broucode doctor        # endpoint, model, one real tool call, one real edit
broucode ui            # the web app: http://127.0.0.1:8765
```

No Podman? Add `--runner local`. Tests still get a timeout, bounded output and an environment with
secret-looking variables removed, but they are not sandboxed.

## Works the way Claude Code, Codex and OpenCode work, on open models

| Capability | Claude Code / Codex / OpenCode | BrouCode |
|---|---|---|
| Conversation in the terminal | `claude` / `codex` / `opencode` | `broucode` (follow-ups, `/diff`, `/undo`, `/plan`, `/skills`) |
| Web or desktop UI | desktop apps | `broucode ui`: local web app, clean *Studio* look (optional retro *Mixtape* theme), smooth motion, phone layout, Wrapped recap |
| Project instructions | `CLAUDE.md` / `AGENTS.md` | reads `BROUCODE.md`, `AGENTS.md`, `CLAUDE.md`; `/init` writes one |
| Skills / custom commands | `SKILL.md`, slash commands | `SKILL.md` skills (same format), `/name` to run one, `/` palette |
| Attach files | `@path` | `@path` and `@folder/` with autocomplete |
| Permission modes | ask · accept edits · plan | **Shift+Tab**: Ask → Auto-accept → Plan |
| Shell commands | Bash / sandboxed exec, with approval | `run_command`: no shell, approval per command, read-only git allow-listed, destructive and network commands refused |
| Edits | diff review, checkpoints, rewind | diff review, hash-checked atomic writes, **checkpoints**: rewind to before any of your messages (hover it → **Rewind**, or `/rewind`), or undo everything; your own later edits are never overwritten |
| Tests as proof | run tests, iterate | controller re-runs the full suite; only exit code 0 = *Verified* |
| Resume sessions | `--resume`, `/resume` | `broucode resume`, and sessions in the web sidebar |
| Headless / CI | `claude -p --output-format json`, `codex exec` | `broucode run "..." --json` (stdout is pure JSON) |
| Models | provider models (Codex/OpenCode can use others) | **open models by default**: Ollama, llama.cpp, vLLM, OpenRouter; or a hosted model such as **Google Gemini** when your laptop is too slow (`--profile gemini --allow-remote`; your code is then sent to Google) |
| Connectors (MCP) | MCP servers / connectors, `/mcp` sign-in | **Catalog** of 12 servers in the web app (or `broucode connector catalog`); local (stdio) and **remote (Streamable HTTP)** servers; **API tokens** filled into headers from your secrets, or **OAuth 2.1 sign-in** (PKCE, dynamic client registration, resource indicators, refresh); your own with `broucode connector add <name> -- <command>` or `--url`. Each tool call asks first unless allowed; **Test** lists the tools |
| Web research | WebSearch / WebFetch, Codex `--search`, Perplexity | **Research mode** (Shift+Tab, or `broucode research "…"`): `web_search` + `web_fetch`, answers with clickable `[n]` citations and source cards. Search with your own SearXNG, Brave (API key) or DuckDuckGo. Local and private addresses are refused; a URL that did not come from the results or from you asks first |
| Build sites and new projects | app builders (Codex cloud, Perplexity Labs) | **+ New project** / `broucode new`, the `website` skill, a sandboxed **Preview** panel (phone width too), and a link-and-asset check when a project has no tests |
| Plugins | Claude Code plugins, marketplaces | `broucode plugin add <folder or git URL>` or the web panel. **Claude Code plugin folders install as they are**: their skills, commands and MCP servers, stdio and HTTP (checked with a real plugin, ponytail 5.3.3) |
| Code review / PRs | `/review`, PR review bots | `broucode review` reviews this branch against its base (or `--pr 42` via the GitHub CLI, `--post` to comment on the PR); `/review` in the web app ends in **Review ready** with **Fix these issues**. Read-only: a review can't edit |
| Editor | VS Code / JetBrains extensions | VS Code integrated terminal + Simple Browser (see [docs/GUIDE.md](docs/GUIDE.md#vs-code)); no extension |
| Hooks | run formatters/linters after edits | `[hooks] after_edit = [...]`: formatter rewrites become part of the edit; linter failures go back to the model |
| Finding the code | repo maps (Aider), code search | a **repo map** of the definitions most related to your request (line numbers included) in the first message, plus search that spreads hits across files |
| Not yet | image input, subagents, cloud tasks | see [docs/research.md](docs/research.md) |

## Three ways to use it

| | Command | What you get |
|---|---|---|
| 🌌 Web app | `broucode ui [--repo C:\src\project]` | Conversation view; **the model's reply types out live** while it thinks; the tab title and a desktop notification tell you when it needs your OK or is done; **Ctrl/⌘ K** for commands; **Copy commit message** on verified results; inline review of edits and commands (**1** apply · **2** reject · **Esc** stop); **Shift+Tab** Ask/Auto/Plan; `/` palette for skills and commands; `@` file autocomplete; sessions; undo; live tokens and cost; **Your BrouCode Wrapped** (`/wrapped`): a story recap of every session and a mixtape cover you can save as PNG. Demo repos built in. |
| 💬 Terminal chat | `broucode` | The same conversation in PowerShell or the VS Code terminal: reply to continue; `@file`, `/skill …`, `/skills`, `/plan`, `/diff`, `/undo`, `/new`, `/exit`. |
| ⚡ One shot | `broucode run "<task>" [--yes] [--plan] [--json]` | Prints the diff, tests and usage (or JSON). Exit code `0` = verified (or a plan with `--plan`). |
| 🔎 Research | `broucode research "<question>" [--json]` | A cited answer from the web (and this folder): numbered sources, read-only. |
| 🌱 New project | `broucode new <folder>` | An empty folder with git; open `broucode ui` there and type `/website …` or describe an app. |
| 🏗️ Project | `broucode build "<spec>" [--yes]` | Plans milestones (with the `build-app` skill), then builds and verifies each one; progress in `PLAN.md` in the session folder. In the web app: plan mode → **Build step by step**. |

![Terminal welcome: the mascot dissolves in, then the shades drop](docs/img/terminal.jpg)

| Working: the model's reply, live | Reviewing an edit |
|---|---|
| ![Working](docs/img/working.jpg) | ![Review](docs/img/review.jpg) |

| `/` palette: skills and commands | Verified (with the particle burst) |
|---|---|
| ![Palette](docs/img/palette.jpg) | ![Verified](docs/img/verified.jpg) |

| Light theme | Phone width |
|---|---|
| ![Light theme](docs/img/light.jpg) | <img src="docs/img/phone.jpg" width="260" alt="Phone layout"> |
| **Research: a cited answer from the web** | **A website with its live preview** |
| ![Research answer with numbered sources](docs/img/research.jpg) | ![Website and preview panel](docs/img/preview.jpg) |
| **Connector catalog: tokens and OAuth sign-in** | **Plugins** (Claude Code plugins install as they are) |
| ![Connector catalog](docs/img/connectors.jpg) | ![Plugins and connectors](docs/img/plugins.jpg) |
| **Optional Mixtape theme** (Appearance → Mixtape) | **Wrapped: your sessions as a story, ending in a mixtape cover** |
| ![Mixtape theme](docs/img/mixtape-home.jpg) | ![Wrapped](docs/img/wrapped.jpg) |

## Skills

A skill is a folder with a `SKILL.md` (the same format Claude Code uses):

```markdown
---
name: release-notes
description: Turn the session diff into release notes in our house style.
---
1. Call show_diff. 2. Group changes into Added / Fixed / Changed. 3. ...
```

Put it in `<repo>/.broucode/skills/<name>/` (shared with your team), `~/.broucode/skills/<name>/` (just you) or
`<repo>/.claude/skills/<name>/` (reused from Claude Code). The model sees only names and descriptions and loads a skill
when one fits (`use_skill`). You can also run one directly: `/fix-bug the cart total is wrong`. `broucode skills` lists them.

Built in (34): **workflow** `test-driven-development`, `systematic-debugging`, `writing-plans`, `executing-plans`,
`verification-before-completion`, `careful-coding`, `brainstorm-design`, `minimal-change` · **fixing** `fix-bug`,
`fix-failing-tests`, `refactor-safely`, `dependency-upgrade`, `performance-profiling` · **building** `build-app`,
`api-design`, `database-migrations`, `frontend-design`, `react-best-practices`, `web-performance`,
`infrastructure-as-code` · **quality** `add-tests`, `webapp-testing`, `code-review`, `security-check` · **writing**
`explain-code`, `write-docs`, `readme-generator`, `commit-message`, `pr-description` · **languages** `python-pytest`,
`java-maven-junit`, `typescript-node` · **meta** `init`, `skill-creator`. The categories follow what 2026 skill
directories report as most used; the text is original. With many skills installed, the prompt describes the 8 most
relevant to your request and lists the rest by name, which keeps small local models fast.

Skills and `AGENTS.md` steer the model; they cannot change what BrouCode allows (paths, approvals, commands, budgets).

Other commands: `broucode resume [SESSION]` continues an interrupted session after re-checking the disk.
`broucode sessions` lists recent sessions. `broucode fixture shop DIR` creates a demo repo.
`broucode bench` runs the benchmark. Every session also writes `~/.broucode/sessions/<id>/handoff.md`,
a plain-language progress file another person or agent can pick up.

## Models

| Profile | Where code goes | Tested here | Use |
|---|---|---|---|
| `local` (default) | stays on your PC | settings match the tested model | Ollama `qwen3:4b-instruct-2507-q4_K_M` |
| `llamacpp` | stays on your PC | **yes, benchmarked** | `llama-server -m Qwen3-4B-Instruct-2507-Q4_K_M.gguf -c 16384 --port 8080` |
| `remote` | your GPU server | no endpoint available | vLLM serving `Qwen/Qwen3-Coder-30B-A3B-Instruct`; set `BROUCODE_REMOTE_BASE_URL` (+ `BROUCODE_REMOTE_API_KEY`) |
| `openrouter` | OpenRouter + the model host | not reachable from the build sandbox | Set `OPENROUTER_API_KEY` and copy a model id (e.g. a DeepSeek model) from openrouter.ai/models into your config. Real cost per call is shown. |

```powershell
$env:OPENROUTER_API_KEY = "<your key>"     # never commit keys; config files hold only the variable name
broucode ui --profile openrouter --allow-remote
```

## Release check (2026-11-19): dev → test → pre-prod → prod

| Stage | What ran | Result |
|---|---|---|
| dev | the automated suite (scripted model) | **150 pass** |
| test | all 1,114 BrouCode-1K tasks replayed through the real controller | **1,114 / 1,114** |
| pre-prod | `pip wheel`, clean venv install, `broucode doctor` with the real 4B model | all 6 doctor checks pass (tool call 12 s, throwaway edit verified in 70 s). **Bug found and fixed:** the wheel shipped without the demo repositories, so `broucode fixture` and the web app's demo buttons crashed on a normal (non-editable) install |
| prod: MCP | real 4B model, *"use the notes MCP server's write_note tool…"* | correct on the first try: 2 model calls, one `mcp_call`, file written |
| prod: discount task | real 4B model, twice | run 1 stopped "going in circles": it quoted test code from memory (wrong indentation, a test name that doesn't exist). The not-found hint now names both mistakes. Run 2 read **verified** but the fix was dead code and no test was added. Requests that ask for a regression test now **enforce fail-to-pass**, and an unproven fix is reported as unresolved |
| prod: BrouCode on BrouCode | real 4B model given a real bug in this repo (line-range insert at end of file), re-run four times on 11-19 while fixing what each run exposed | **Not solved, but every BrouCode obstacle is gone.** Before: wrong file. Now: the repo map sends its first step straight to `_apply_line_edits`; a quote at the wrong indentation is repaired; running a source file instead of its tests is explained; an empty SEARCH appends a test. What remains is the 4B model's reasoning (its fix and test were wrong). The last run was cut short when the 15 GB machine ran out of memory: the task runs this repo's full suite next to the 10 GB model |
| UI | Chromium (Playwright): boot, intro, palette, review → apply → verified, Wrapped, Save image, Esc, reduced motion, phone | no console errors; no horizontal overflow at 390 px; **bugs found and fixed:** text showing through the palette, a frame-rate-dependent boot on slow machines, a stamp covering the title on phones, the verb roller losing its text clip |

## Status (measured 2026-11-18)

| | |
|---|---|
| Tested model / runtime | Qwen3-4B-Instruct-2507, GGUF Q4_K_M (unsloth build, 2.50 GB, sha256 `3605803b…c67e597`), llama-cpp-python 0.3.16 server, 16k context, CPU only (4 vCPU) |
| Web app, real model | discount task verified in 2 min 42 s (6 model calls, 8.4k + 0.3k tokens); no console errors; layout checked at desktop, tablet and phone widths in light and dark |
| `/fix-bug` skill, real model (1 run each, anecdote) | hidden acceptance checks on the discount task: 2–3 of 5 without the skill, then 0/5 (the skill's search advice confused the model), then **4 of 5** after fixing the skill and adding two controller hints (phrase search falls back to words; an edit sent to the wrong file names the right one). Still misses the cart bug. |
| `broucode doctor` | all checks pass: tool call 8 s; throwaway edit verified in 45 s |
| Benchmark (13 tasks, 7 held out, 1 trial each) | **6/13 pass** with `edit_format = "blocks"` (held-out 4/7) vs 2/13 for the JSON-edit baseline (held-out 1/7). [Details](docs/benchmark.md) |
| Automated tests | 150 (scripted model; no inference needed) |
| BrouCode-1K | 1,114 tasks; **1,114/1,114 pass end to end with the reference fixes** (proves every task is valid) |
| BrouCode-1K, real 4B model on CPU | re-run 2026-11-19: **5/18 accepted** (28%, 95% CI 12–51%), and wrong fixes reported as "verified" fell from 7 to 1. First run (11-18): **2/18 accepted** (95% CI 3–33%). The main failure: 7/18 runs were "verified" (visible suite green) but the hidden tests still failed. That motivated the new `prove_fix` option (fail-to-pass). [details](docs/benchmark-1k.md) |
| Not tested here | Windows itself, Ollama, the Podman runner, remote and OpenRouter profiles (unreachable from the build sandbox) |

The 4B model handles small, well-localised fixes. It often stops after the first plausible patch: in the demo
it fixed `pricing.py` but not the same bug in `cart.py`. **Read the diff**, and reply *"also fix the cart"* when
something is missing.

## How it works

```
INSPECT ─► MODEL ─► propose_patch ─► PROPOSED_EDIT ─► AWAIT_APPROVAL ─► APPLY ─┐
   │         ▲  └──► search/read/list/diff ───────────────────────────────────┤
   │         │  └──► run_tests ─► EXECUTE ──(exit code + bounded excerpt)──────┤
   │         └────────────────────────────────────────────────────────────────┘
   └ git status, file list    finish ─► VERIFY (controller runs full suite) ─► COMPLETE ─► reply = next turn
```

* **The model proposes, the controller decides.** Each turn the model returns one typed tool call (`list_files`, `search_text`, `read_file`, `propose_patch`, `show_diff`, `run_tests`, `finish`). Every call is schema-validated. Invalid output gets an error message back and counts against a budget.
* **Edits** are search/replace pairs. Small local models write the code as raw SEARCH/REPLACE blocks (`edit_format = "blocks"`) because escaping Python inside JSON was their main failure. Before showing the diff, the controller checks that each search text is unique (tolerating collapsed blank lines and copied line numbers), the path is inside the repo after resolving symlinks, `.git` isn't touched, the model has read the current version of the file, and the result still compiles (Python).
* **Applying** happens only if the file still has the SHA-256 it had when the patch was proposed. The write is atomic (temp file + fsync + rename), and the intent is journaled *before* the bytes change, so a crash can never cause a double apply. CRLF files keep CRLF.
* **Verification**: the model chooses only a test *target*. The command comes from your config, never from the repository. `finish` triggers a full-suite run by the controller.
* **Conversation**: a reply continues the same session (history, read hashes and the patch journal carry over; budgets restart per turn). **Undo** restores every file to what the session first saw and skips files you changed afterwards.
* **Stops** on verified, a stop request, budgets (model calls, tokens, wall clock, failing runs after edits, consecutive invalid actions), or the same action repeated 3 times on an unchanged tree.
* **Your edits are safe.** Pre-existing dirty files are listed to the model as "do not revert". The final diff is computed against what the session first saw, so your uncommitted work never shows up as the agent's change.
* **Resume**: `state.json` and `trace.jsonl` are saved after every step. On resume, half-applied patches are reconciled from disk hashes, changed files must be re-read, and earlier test passes are discarded if the tree changed.
* **Web app security**: listens on 127.0.0.1 only, checks the Host header, requires a per-launch token on every action, uses a strict CSP, and loads nothing from the internet.

Design notes and the reference-behaviour table: [docs/research.md](docs/research.md). A recorded real run: [docs/demo-trace.md](docs/demo-trace.md).

## Model sizing on the target laptop (i7-1255U, 16 GB, no discrete GPU)

| | Qwen3-4B-Instruct-2507 Q4_K_M (local, **tested**) | Qwen3-Coder-30B-A3B-Instruct Q4_K_M |
|---|---|---|
| License | Apache-2.0 | Apache-2.0 |
| Weights file | 2.50 GB (measured, sha256 `3605803b…`) | 18.56 GB (measured from registry manifest) |
| KV cache per token (f16) | 144 KiB (36 layers × 8 KV heads × 128 × 2 × 2 B), 16k ctx = 2.25 GiB (measured) | 96 KiB (48 layers × 4 KV heads), 16k ctx = 1.5 GiB |
| Compute buffers | ≈1.1 GiB (measured, batch 512) | ≈1 GiB |
| Total at 16k ctx | ≈ 5.9 GB | ≈ 21 GB → **does not fit in 16 GB** |
| Left for Windows (~4 GB), VS Code (~1.5 GB), Podman VM (~1–2 GB) | ≈ 3–5 GB headroom | none |

Having only 3B *active* parameters makes the MoE fast per token, but all 30B parameters must still be resident.
On this laptop the 30B is a remote-only option (for example one 48 GB GPU with `Qwen/Qwen3-Coder-30B-A3B-Instruct-FP8`
on vLLM, or a 24 GB GPU with the Q4_K_M GGUF and ≤32k context). Cap the Podman/WSL VM with
`%USERPROFILE%\.wslconfig` → `[wsl2] memory=4GB`.

## Development

```powershell
py -m pip install -e .[dev]
py -m pytest -q                      # 214 tests; scripted model, no inference needed (browser tests need Node + Playwright, else skipped)
python bench\generate.py             # regenerate the 1,097 generated tasks (deterministic)
broucode bench --suite all --profile oracle --workers 4 --quiet   # validate all 1,114 tasks
broucode bench --profile oracle      # harness self-test: replays reference solutions, all must pass
```

The tests drive the real controller, workspace, test runner and web server with a deterministic scripted
"model". They cover malformed output, a stale patch, an unrelated dirty file, cancellation and resume, a crash
after write, a failing test followed by a repair, follow-ups, undo, budgets, repeated actions, and the web
app's API and security checks, skills, plan mode, @mentions and command permissions.
