# BrouCode in 5 minutes

**BrouCode is a coding assistant that runs on your own computer with free, open AI models.**
You describe a change in plain words. It finds the code, shows you the edit, waits for your OK,
and proves the result with *your* tests.

![BrouCode home screen](img/home.jpg)

---

## 1. The big picture

```mermaid
flowchart LR
    You(["🧑‍💻 You<br/>describe a change"]) --> BC["🔮 BrouCode<br/>the controller"]
    BC <-->|"asks for the next step"| AI["🧠 AI model<br/>runs on your PC"]
    BC -->|"search · read"| Repo[("📁 Your repository")]
    BC -->|"edit, only after your OK"| Repo
    BC -->|"run"| Tests["🧪 Your tests<br/>in a sandbox"]
    Tests -->|"pass / fail"| BC
    BC -->|"diff + proof"| You
```

The AI model only **suggests** the next step. BrouCode decides what is allowed, what you must approve,
and when the job is really done.

---

## 2. What happens when you press Enter

```mermaid
sequenceDiagram
    actor You
    participant B as BrouCode
    participant M as AI model
    participant F as Files
    participant T as Tests
    You->>B: "Zero-percent discounts should keep the price"
    B->>M: task + list of files
    M->>B: search "discount"
    B->>F: search (read-only)
    M->>B: read shop/pricing.py
    M->>B: propose an edit
    B->>You: show the diff: Apply?
    You->>B: Apply (key 1)
    B->>F: write (only if the file hasn't changed)
    M->>B: run the tests
    B->>T: run (no network, read-only)
    T-->>B: passed
    M->>B: finish
    B->>T: run the FULL suite itself
    T-->>B: passed
    B->>You: ✅ Verified + diff + cost
```

| You see | It means |
|---|---|
| ![Working](img/working.jpg) | **Working.** The status line shows what it's doing, the time, and tokens used. While the model writes, its reply types out live underneath (≈ marks token counts the server didn't report exactly). Switch tabs if you like: the tab title and a notification tell you when it needs your OK or is done. |
| ![Review](img/review.jpg) | **Needs your OK.** Nothing has been written yet. Press **1** to apply, **2** to reject, **Esc** to stop. |
| ![Verified](img/verified.jpg) | **Verified.** Your full test suite passed on the final code. Undo, copy the diff, **copy a ready-made commit message**, or reply to keep going. Changed your mind about one request? Hover your message and press **Rewind** to put the files back to just before it. |

---

## 3. Safety rules you can count on

| Rule | What it means for you |
|---|---|
| 🛡️ **You approve every edit** | Each change appears as a diff first (unless you switch to *Auto-accept*). |
| 🔒 **Stays inside the repo** | No paths outside the folder, no writing through symlinks, never touches `.git`. |
| ✋ **Your edits win** | An edit is written only if the file still matches what the AI read. Undo skips files you changed afterwards. |
| ✅ **"Done" needs proof** | *Verified* comes from your test runner's exit code, never from the AI saying so. |
| 📦 **Tests run boxed** | In Podman: no network, read-only repo, CPU, memory and process limits. |
| ⌨️ **Commands ask first** | The model can ask to run a command (no shell, no pipes). Read-only `git status/diff/log` run straight away; anything else needs your OK; `git push`, `rm -r`, `curl`, shells and the like are always refused. |
| 🏠 **Local by default** | Code leaves your PC only with `--allow-remote`, and BrouCode never switches to a remote model on its own. |
| ⏸️ **Crash-safe** | If it's interrupted, `broucode resume` re-checks the disk first and never applies an edit twice. |

---

## 4. Set up on Windows (about 10 minutes)

```powershell
# 1. Install BrouCode (needs Python 3.11+ and Git)
git clone <this repo> broucode; cd broucode
py -m pip install -e .

# 2. Get a free local model (about 2.5 GB)
winget install Ollama.Ollama
ollama pull qwen3:4b-instruct-2507-q4_K_M

# 3. Put the settings file in your user folder (not in any repo)
mkdir $env:USERPROFILE\.broucode -Force
copy examples\config.example.toml $env:USERPROFILE\.broucode\config.toml

# 4. Optional but recommended: a sandbox for running tests
podman machine init; podman machine start
podman build -t localhost/broucode-runner:py312 runner\

# 5. Check everything works
broucode doctor
```

`doctor` checks the model server, the model's name, one real tool call, and one real edit on a throwaway project.
If the model loads but can't produce a valid edit, it says so.

---

## 5. Three ways to use it

| | Start it with | Best for |
|---|---|---|
| 🌌 **Web app** | `broucode ui` | Reviewing diffs comfortably, follow-ups, undo. Opens `http://127.0.0.1:8765`. |
| 💬 **Terminal chat** | `broucode` | Staying in PowerShell or the VS Code terminal. Reply to continue; `/diff`, `/undo`, `/new`, `/exit`. |
| ⚡ **One shot** | `broucode run "..."` | Scripts and quick fixes. Exit code 0 means verified. |

Keyboard shortcuts in the web app: **Ctrl/⌘ K** commands · **Enter** send · **Shift+Enter** new line · **Shift+Tab** ask/auto-accept ·
**1 / 2 / Esc** apply / reject / stop.

### VS Code

No extension needed. In VS Code open your project, then in the integrated terminal (**Ctrl+`**):

```powershell
broucode ui --repo . --no-browser
```

Press **Ctrl+Shift+P** → **Simple Browser: Show** → paste the `http://127.0.0.1:8765/` address it printed.
The web app now sits in an editor tab next to your code, and edits it applies show up in VS Code's Source Control
view. Prefer the terminal? Just run `broucode` in the same terminal.

The Simple Browser can't open new tabs or show dialogs. BrouCode works around that: **Rewind** asks you to click a
second time instead of showing a dialog, and **Open in new tab** or **Sign in** copy the address for you to paste into
your normal browser. Keep the terminal that runs `broucode ui` open: closing it stops the app.

### Two looks, and your Wrapped

The web app starts in **Studio**: a calm, professional look that suits any team. If you like something louder, choose
**Mixtape** under **Appearance** at the bottom of the sidebar (or type `/theme`). Your browser remembers the choice.

| Studio (default) | Mixtape (optional) |
|---|---|
| ![Studio](img/home.jpg) | ![Mixtape](img/mixtape-home.jpg) |

In Mixtape, BrouCode's mascot (a pixel portrait in "deal with it" shades) flies together pixel by pixel when the app loads,
the shades drop, and it dissolves away as the app appears. While it works, the record spins faster and the tonearm drops,
and verified results get a rubber **VERIFIED** stamp.

![Mixtape boot](img/boot.jpg)

The terminal (`broucode`) always greets you with the mascot, like Claude Code's welcome screen: it dissolves in pixel by pixel,
the shades drop, and the model and repository appear beside it. In a terminal without colour (or with `NO_COLOR` set) you get plain text.

![Terminal welcome](img/terminal.jpg)

Click **Your BrouCode Wrapped** in the sidebar (or type `/wrapped`) for a story of all your sessions: time together, how many your tests verified,
lines changed, the files you touched, your skills, and a coding persona. It ends with **your mixtape cover**: a 1080×1350 PNG with your tracklist. Press **Save image** to keep it.
Use the arrow keys or tap the left/right side to move between slides, press and hold to pause, and **Esc** to close.

| Wrapped | Your mixtape |
|---|---|
| ![Wrapped](img/wrapped.jpg) | <img src="img/mixtape.jpg" width="320" alt="Mixtape cover"> |

---

## 6. Skills, commands and modes

![Command palette](img/palette.jpg)

| Type | What happens |
|---|---|
| `/` | Opens the palette: built-in commands (`/help`, `/new`, `/diff`, `/undo`, `/plan`, `/ask`, `/auto`) and every skill. |
| `/fix-bug the cart total is wrong` | Runs a **skill**: an expert checklist the model follows (36 built in, or write your own `SKILL.md`). |
| `@shop/pricing.py` or `@shop/` | Attaches a file (or a folder listing) to your message, so the model can start right away. |
| **Shift+Tab** | Cycles **Ask** (approve each edit) → **Auto-accept** (edits apply, commands still ask) → **Plan** (read-only; ends with a plan and a *Run this plan* button). |

```mermaid
flowchart LR
    A["🛡️ Ask<br/>you approve each edit"] -->|Shift+Tab| B["✨ Auto-accept<br/>edits apply, commands still ask"]
    B -->|Shift+Tab| C["🗺️ Plan<br/>read-only, ends with a plan"]
    C -->|Shift+Tab| A
```

**Building something big:** `broucode build "<what to build>"` (or plan mode → **Build step by step** in the web app)
turns the plan into milestones and builds them one by one. Each milestone must pass your full test suite before the next one starts.

```mermaid
flowchart LR
    S["📝 spec"] --> P["🗺️ plan<br/>(read-only)"] --> M1["🧱 milestone 1<br/>code + tests"] --> V1{"✅ suite<br/>passes?"}
    V1 -->|yes| M2["🧱 milestone 2"] --> V2{"✅"} -->|yes| D["🎉 done"]
    V1 -->|no| X["⏹️ stop and report"]
    V2 -->|no| X
```

**Review a change or a pull request:** type `/review` (or `/review 42` for GitHub pull request #42) in the web app, or run
`broucode review` (`--pr 42`, and `--post` to comment on it; pull requests need the GitHub CLI, `gh`, logged in). BrouCode
reads the change and the code around it without editing anything, then lists findings by severity with file and line.
**Fix these issues** turns the review into a normal, approved fix.

**Research:** press **Shift+Tab** until the mode says **Research · web** (or click **Research** on the start screen, or
run `broucode research "question"`). BrouCode searches, opens the best pages and answers with numbered citations: click a
number to open its source. Only the search queries and the pages it opens go to the internet; your code stays local.
Pick the search engine in `~/.broucode/config.toml`:

```toml
[web]
searxng_url = "http://127.0.0.1:8888"   # your own SearXNG (open source, no key), or:
# engine = "brave"                      # with BRAVE_API_KEY, or `broucode connector secret web BRAVE_API_KEY`
# enabled = true                        # web tools in every mode, not only Research
```

With nothing set it uses DuckDuckGo's plain HTML page. BrouCode never opens local or private addresses, and asks before
opening a link that did not come from the search results or from you (a page cannot quietly send your data elsewhere).

**Build a website or start a new project:** click **Build a website** (or **+ New project** under Repository), give it a
name, and BrouCode makes an empty folder with git in `~/broucode-projects`. Then describe the site after `/website`.
Every file is a reviewed edit as usual. Press **Preview** (top right) to see the live site beside the conversation;
the phone button shows it at phone width. With no test suite, BrouCode checks that every link, stylesheet, script and
image exists before it says done. From a terminal: `broucode new my-site`.

**Plugins & connectors:** open **Plugins & connectors** in the sidebar (or `/plugins`). The **Catalog** adds popular
connectors in one click: GitHub (paste a personal access token), Notion, Linear and Sentry (**sign in** in your browser
with OAuth), Playwright, Context7, Brave Search, Fetch, Filesystem, Git, Memory. Add your own by name with the command
that starts it, or the `https://` URL of a remote server with **API token** or **Sign in (OAuth)**, then press **Test** to
see its tools. Tokens go to `~/.broucode/secrets.json` (readable only by you) and are never shown again.
From a terminal: `broucode connector catalog|add|secret|login|list|remove` and `broucode plugin add|list|remove`.
Install a plugin from a folder or a git URL; Claude Code plugin folders work as they are (their skills, commands and
MCP servers). Everything lives in your BrouCode folder, never in a repository, and runs with your permissions, so add
only ones you trust.

**MCP servers:** add `[mcp.servers.<name>]` with a `command` to `~/.broucode/config.toml` (example in
`examples/config.example.toml`). The model sees each server's tools and calls them with `mcp_call`. Every call asks you
first unless you list the tool in `allow_tools`. `broucode doctor` checks each server starts. A repository can never add
servers. They run on your machine, outside the test sandbox, so only add servers you trust.

**Project instructions:** put an `AGENTS.md` (or `BROUCODE.md` / `CLAUDE.md`) at the repo root with your build commands and
conventions; BrouCode passes it to the model at the start of every session. `/init` writes a first version for you.

---

## 7. Pick a model

**Too slow on your laptop? Use Google Gemini in the cloud.** A small local model on a laptop CPU takes seconds per step;
a hosted model answers in about one. Your code is then sent to Google, so BrouCode asks for `--allow-remote`.

1. Open [Google AI Studio](https://aistudio.google.com), sign in with your Google account, and create an **API key**.
   The free tier works without billing (with low rate limits; BrouCode waits and retries when it hits them).
   A Google AI Pro subscription does not cover API calls by itself; its monthly Google Cloud credits can, once you
   link Cloud billing to the key's project.
2. Save the key as an environment variable (Command Prompt), then open a new terminal:
   `setx GEMINI_API_KEY "your-key"`   (PowerShell: `[Environment]::SetEnvironmentVariable("GEMINI_API_KEY", "your-key", "User")`)
3. Copy the `[profiles.gemini]` block from `examples/config.example.toml` into your `config.toml` (or copy the whole file again).
4. Check it: `broucode doctor --profile gemini --allow-remote --runner local`. If the model name is wrong, it lists the right ones.
5. Use it: `broucode ui --profile gemini --allow-remote --runner local`. To make it the default, set
   `default_profile = "gemini"` at the top of `config.toml` (you still pass `--allow-remote`).


```mermaid
flowchart TD
    Q{"Is it OK for your code<br/>to leave your PC?"} -->|"No"| L["🏠 local (Ollama)<br/>free · private · ~6 words/sec on a laptop CPU"]
    Q -->|"Yes"| C{"Have your own GPU server?"}
    C -->|"Yes"| R["🖥️ remote (vLLM)<br/>Qwen3-Coder-30B-A3B · fast"]
    C -->|"No"| O["☁️ openrouter<br/>many hosted open models · pay per token"]
```

| Profile | Where the code goes | Cost | How to use |
|---|---|---|---|
| `local` (default) | Stays on your PC | Free | Ollama running |
| `llamacpp` | Stays on your PC | Free | `llama-server ... --port 8080`, add `--profile llamacpp` |
| `remote` | Your GPU server | Your hardware | Set `BROUCODE_REMOTE_BASE_URL`, add `--profile remote --allow-remote` |
| `openrouter` | OpenRouter and the model's host | Real cost per call, shown in the result card | Set `OPENROUTER_API_KEY`, put a model id from openrouter.ai/models in your config, add `--profile openrouter --allow-remote` |

Your laptop (i7-1255U, 16 GB): the 4B model needs about 5–6 GB with a 16k context. A 30B model doesn't fit in
16 GB, so use it remotely.

---

## 8. What "Verified" means (and doesn't)

> ✅ **Verified** = your existing test suite passes on the final code.
> ⚠️ It does **not** prove the change is complete. In our demo, the small model fixed `pricing.py`
> but missed the same bug in `cart.py`. The tests still passed because none covered it.
> **Read the diff.** If something is missing, just reply: *"also fix the cart"*.

After the tests pass, BrouCode also checks what tests rarely cover, in the files the session wrote: every link,
stylesheet, script and image in its web pages exists; JSON files parse; YAML files (docker-compose, CI workflows) use no
tabs (and parse, when PyYAML is installed); a Dockerfile starts with `FROM` and only `COPY`s files that exist. A problem
goes back to the model to fix before it may say done. A project with no tests at all ends as **Done, not verified**,
unless it is a website, where the link check is the verification.

---

## 9. When something goes wrong

| You see | Do this |
|---|---|
| `cannot reach http://127.0.0.1:11434` | Start Ollama (or `llama-server`), then run `broucode doctor`. |
| `model identity` fails in doctor | `ollama pull <model>`, or fix `model` in `~/.broucode/config.toml`. |
| `No container runtime found` | Install Podman, or add `--runner local` (tests then run without a sandbox). |
| `needs --allow-remote` | Intended: you picked a non-local model. Add the flag only if that's OK. |
| "Stopped: the model was going in circles" | Rephrase the request more specifically, or name the function. |
| Edits look wrong | Press **Reject**, or **Undo all changes** after a run. Your own later edits are kept. |
| It crashed or you closed it | `broucode resume` continues safely, or click the session in the web app's sidebar. |
| "REFUSED: ... is not allowed" | The model tried a destructive, network or shell command. Run it yourself if you really want it. |
| The model keeps searching | Point it at the code: `@path/to/file.py`, or name the function. |

---

## 10. How the code is organised

```mermaid
flowchart LR
    cli["cli.py<br/>commands + terminal chat"] --> agent
    webui["webui.py + ui.html<br/>web app"] --> agent
    agent["agent.py<br/>THE control loop"] --> providers["providers.py<br/>talks to any model server"]
    agent --> workspace["workspace.py<br/>safe paths · diffs · atomic writes · undo"]
    agent --> runner["runner.py<br/>sandboxed tests"]
    agent --> session["session.py<br/>save · resume · trace"]
    agent --> tools["tools.py<br/>the 10 tools the model may use"]
    agent --> mcp["mcp.py<br/>your MCP servers"]
    agent --> skills["skills.py + builtin_skills/<br/>playbooks + AGENTS.md"]
```

| File | One-line job |
|---|---|
| `broucode/agent.py` | The loop: ask the model, check the action, approve, apply, test, verify. Start reading here. |
| `broucode/tools.py` | `list_files`, `search_text`, `read_file`, `propose_patch`, `show_diff`, `run_tests`, `run_command`, `use_skill`, `mcp_call`, `finish`. |
| `broucode/mcp.py` | The MCP client: starts your configured servers, lists their tools, calls them. |
| `broucode/skills.py` | Finds `SKILL.md` files and `AGENTS.md`; the 36 built-in skills live in `broucode/builtin_skills/`. |
| `broucode/workspace.py` | Path checks, patch validation, hash-checked atomic writes, the session diff. |
| `broucode/runner.py` | Runs tests in Podman (or locally), with timeouts and bounded output. |
| `broucode/providers.py` | OpenAI-compatible client (Ollama, llama.cpp, vLLM, OpenRouter) plus a scripted fake for tests. |
| `broucode/session.py` | `~/.broucode/sessions/<id>/`: `state.json`, `trace.jsonl`, `handoff.md`. |
| `broucode/webui.py`, `ui.html` | The web app: one local server, one self-contained page, no internet needed. Motion is a small spring engine on the browser's own animation API. |
| `broucode/assets/brou.webp` | The BrouCode symbol (the record label, avatar and mixtape cover art), inlined into the page by the server. |
| `bench/` | 13 benchmark tasks with hidden tests. Results are in [benchmark.md](benchmark.md). |

Every finished session leaves a **`handoff.md`** (task, status, files, tests, diff), so a person or another
agent can pick up where it stopped.
