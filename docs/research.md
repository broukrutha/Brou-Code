# Reference behaviour → our design

Sources: Claude Code docs read on 2026-11-18 (`how-claude-code-works`, `checkpointing`,
`permissions` at code.claude.com/docs), Aider docs (`edit-formats`, `repomap`), and our own runs
of broucode on the fixture repos. Tags: **[doc]** = documented by the vendor, **[obs]** = observed
in our runs, **[design]** = our choice.

| User-visible behavior | Source or observation | Our design | Acceptance test |
|---|---|---|---|
| Agent finds the right file without being told a filename | [doc] Claude Code's loop is "gather context → take action → verify", using search tools (glob/grep/read) rather than a prebuilt index. [doc] Aider instead sends a *repo map* (tree-sitter symbols ranked by a graph algorithm, ~1k-token budget). | [design] Agentic search, no index: the first prompt carries the file list + git status; the model uses `search_text` / `read_file` (line ranges, 200-line cap). Trade-off vs Aider: no parse step or language grammars, but more turns on large repos. An index is only added if traces show search turns dominate. | `test_failing_test_then_successful_repair`; every benchmark prompt omits filenames; [obs] Qwen3-4B found `shop/pricing.py` with one search in the demo trace. |
| Edits are shown before they land and can be refused | [doc] Claude Code asks permission for file edits by default; permission modes can auto-accept. [doc] Aider uses search/replace blocks validated against the file. | [design] `propose_patch` = JSON search/replace pairs. Controller validates: path inside workspace (realpath, symlinks, `.git` protected), each `old` unique, result compiles (Python), file was read at its current hash. Shows a unified diff; asks y/n/q (`--yes` to auto-approve). | `test_patch_validation_errors`, `test_rejected_patch_is_not_written`, `test_edit_requires_prior_read`, `test_symlink_escape_rejected_and_hidden` |
| Between proposal and bytes on disk | [doc] Claude Code snapshots files before edits (checkpoints, `/rewind`). | [design] Patch records `base_sha`/`new_sha`. Journal saved (`applying`) **before** the write; write = temp file + fsync + atomic `os.replace`, only if the file still hashes to `base_sha`; else *stale* and the model is told to re-read. CRLF files keep CRLF. | `test_stale_patch_user_edit_during_approval`, `test_stale_patch_not_applied`, `test_crlf_files_keep_windows_line_endings`, `test_apply_is_idempotent` |
| A failing test changes the next action | [doc] Claude Code runs tests and iterates on failures. | [design] `run_tests` (configured command; model picks only a validated target). Non-zero exit → a bounded excerpt (tail, or structured assertion+frames variant) goes back as untrusted tool output; repair budget counts failing runs after edits. `finish` triggers a controller-run full suite; only exit 0 can produce `VERIFIED`. | `test_failing_test_then_successful_repair`, `test_finish_requires_passing_suite_from_runner` |
| Interruption and resume | [doc] Claude Code stores sessions as JSONL and resumes with `--continue/--resume`; checkpoints don't track external changes. | [design] `state.json` (atomic) + `trace.jsonl` per session in `~/.broucode/sessions`. On `broucode resume`: patches in `approved/applying` are reconciled from disk hashes (applied → recorded, unapplied → re-approval, other → stale); files the model read are re-hashed and changed ones must be re-read; any tree change invalidates earlier test passes. | `test_crash_after_write_does_not_double_apply`, `test_resume_detects_external_change_and_requires_reread`, `test_cancel_at_approval_then_resume_reasks` |
| Context stays bounded | [doc] Claude Code auto-compacts the conversation near the limit. | [design] Tool output capped at 6k chars; append-only history (keeps llama.cpp/Ollama prefix KV-cache warm: [obs] server log shows "prefix-match hit" and only new tokens evaluated); old tool output elided only past a soft token budget. | `test_dedup_reads_option`; traces record per-call prompt tokens |
| Commands are permissioned | [doc] Claude Code permission rules allow/deny tools and Bash commands. | [design] No shell tool. Test command comes from user config (never from the repo); runs in Podman with `--network=none`, read-only mount, CPU/mem/pid limits; `local` runner must be chosen explicitly and still scrubs secret-looking env vars. | `test_runner_rejects_injection_and_outside_targets`, `test_container_command_is_isolated`, `test_runner_scrubs_secrets`, `test_runner_timeout_and_bounded_output` |
| Model choice / data locality | [obs] product-level choice in Claude Code is the model menu. | [design] Profiles in `~/.broucode/config.toml`; one OpenAI-compatible adapter for Ollama, llama.cpp and remote vLLM. Non-loopback endpoints refuse to start without `--allow-remote`; no automatic fallback. | `test_remote_profile_requires_explicit_opt_in`, `test_local_profile_does_not_fall_back` |
| Agent stops sensibly | [obs] loops are the main failure mode of small models. | [design] Stop on: verified, user quit, budgets (model calls, tokens, wall clock, repairs, consecutive invalid actions), or the same tool call 3x on an unchanged tree. | `test_repeated_ineffective_action_stops`, `test_budget_exhaustion`, `test_malformed_model_output_is_reported_and_bounded` |

## Engineering trade-off examined in Aider

Aider supports several edit formats (`whole`, `diff` search/replace, `udiff`) and picks per model,
because weaker models fail differently on each. "Whole file" is robust but costs output tokens
proportional to file size; search/replace is cheap but fails when the model mis-copies the
`old` text. On CPU inference output tokens are the expensive part ([obs] ~6 tok/s decode vs ~50 tok/s
prompt eval on 4 cores), so we use search/replace and make its failure cheap: exact-match
validation with a "closest line" hint, so the model can retry without re-reading the file.

## Ideas checked against a third-party walkthrough (DeepSeek Harness + an app-cloning tool)

| Idea from the video | Decision |
|---|---|
| Cheap hosted open model through OpenRouter | **Adopted** as the `openrouter` profile, with real per-call cost shown in the result card. It still requires `--allow-remote`. |
| "Keep a progress file so another AI can pick up the work" | **Adopted**: every session writes `handoff.md`. |
| "Don't claim you're done just because the code builds" | Already enforced: *Verified* only comes from the controller's own full-suite run. |
| "If a tool can't read something, say so instead of pretending" | Already enforced: tool errors go back to the model and into the transcript. |
| Switching the agent from workspace-only to "full access" | **Rejected.** Path boundaries and the sandboxed runner are what make it safe to run on your laptop. |
| Reverse-engineering and cloning other companies' apps | **Out of scope.** BrouCode works on repositories you own. |

## Gap analysis against Claude Code, Codex and OpenCode (updated 2026-11-19)

| Capability | Status in BrouCode | Notes |
|---|---|---|
| Interactive terminal session, follow-ups | done | `broucode` |
| Project instructions file | done | `BROUCODE.md` / `AGENTS.md` / `CLAUDE.md`, bounded to 4k chars, passed as owner-written guidance |
| Skills (progressive disclosure) and slash invocation | done | same `SKILL.md` format; 36 built-in |
| `@` file mentions | done | the attached file counts as read, so the model can edit without a separate read turn |
| Plan mode | done | edits, commands and tests refused; ends with status `planned` |
| Shell commands with approval | done | shell-free argv; allow-list, deny-list, per-command approval; runs locally (tests stay sandboxed) |
| Resume and session list | done | CLI `resume`, web sidebar (events saved per session) |
| Headless JSON output | done | `run --json` |
| Undo / checkpoints | done (2026-11-19) | every user message is a checkpoint; rewind restores the files to just before it (web: **Rewind** on the message; CLI: `/rewind`), like Claude Code's `/rewind`. Your later edits are skipped, never overwritten. Files changed by commands or MCP tools are not tracked, as in Claude Code |
| Repo map | done (2026-11-19) | Aider-style outline of definitions (Python via `ast`, other languages by pattern), ranked by overlap with the request, ~600 tokens. Measured 11-19: on 6 large/hard BrouCode-1K tasks it changed nothing (same files found, 0/6 vs 1/6, all out of the 300 s CPU budget, first call ~15 s slower); on the real BrouCode repo it fixed localization outright (first step went to the buggy function instead of the wrong file). On by default; `--variant blocks-nomap` turns it off |
| Hooks | done (2026-11-19) | `[hooks] after_edit`, like Claude Code's PostToolUse hooks on edits: formatter rewrites are folded into the edit; failures (lint) go back to the model, as Aider does |
| Plugins | done (2026-11-19) | Claude Code plugin layout (`.claude-plugin/plugin.json`, `skills/`, `commands/`, `.mcp.json` with `${CLAUDE_PLUGIN_ROOT}`), installed from a folder or git URL into `~/.broucode/plugins`. Not used: plugin hooks and agents, and the old SSE transport (stdio and Streamable HTTP servers are) |
| Connectors | done (2026-11-19) | MCP servers from plugins, `connectors.json` (CLI or web panel) and the config file, with a per-connector Test; a catalog of 12; token headers (`${NAME}` filled from `secrets.json`, 0600) and OAuth 2.1 sign-in for remote servers |
| Code / PR review | done (2026-11-19) | read-only review of branch changes or a GitHub PR (`gh`); real-model check: the 4B model found a planted reversed-discount bug |
| MCP servers | done (2026-11-19) | stdio and Streamable HTTP clients (JSON or SSE answers, `Mcp-Session-Id`), standard library only: handshake, paginated `tools/list`, `tools/call`; user config only; per-call approval unless allow-listed; file changes invalidate earlier test passes |
| IDE | partial | VS Code integrated terminal + Simple Browser on `broucode ui`; no extension, no inline diff in the editor |
| Line-range edits anchored to the read hash | done, unmeasured (2026-11-19) | `{"start_line", "end_line", "new"}`; accepted only if the model was shown those lines of the current version (refused after BrouCode's own edit until re-read). Told to the model in blocks mode with `line_edits = true`; measure with `--variant blocks+lines` |
| Web search and fetch | done (2026-11-19) | only when you turn it on (Research mode, `--web`, `[web] enabled`); see the next section for the approval design |
| Website preview, new projects | done (2026-11-19) | sandboxed preview route (CSP `sandbox`, no same-origin, separate token); projects with no tests get a link-and-asset check instead of a false *verified* |
| Image input, subagents, cloud tasks | not done | images need a vision model; subagents and cloud runs cost more 4B-CPU time than they save |

Real-model lessons from adding skills (Qwen3-4B, one run each):
* A skill that said "search for the words in the report" made the model search whole phrases and loop (0 hits × 18).
  Skills for small models must give concrete, literal instructions ("search one identifier at a time").
* Two controller hints fixed the follow-on failures deterministically: a phrase search with no hits falls back to its
  individual words, and an edit whose text belongs to another file says which file.


## Research notes (2026-11-19)

* **Localization is the bottleneck for small models.** Aider builds a repository map with tree-sitter and uses it
  to decide which file to edit (26.3% on SWE-bench Lite in its own write-up, cited by LocAgent). Later work splits
  localization into file-level and line-level steps for small models (Co-PatcherR), or gives one model a compact set
  of repository tools: file view, code search, tree inspection, import graph (SHERLOC, a 2026 preprint). Sources:
  [LocAgent](https://arxiv.org/pdf/2503.09089), [SHERLOC](https://arxiv.org/pdf/2606.24820),
  [issue-resolution survey](https://arxiv.org/pdf/2512.22256).
* **Checkpoints**: Claude Code snapshots the files it edits at every user prompt, keeps them with the conversation,
  and restores them with `/rewind`. It does not track files changed by shell commands
  ([docs](https://code.claude.com/docs/en/checkpointing)).
* **Hooks**: user-defined shell commands at lifecycle points; the common case is a PostToolUse hook on edits that
  runs a formatter ([hooks guide](https://code.claude.com/docs/en/hooks-guide)).
* Comparison articles agree on the field (Claude Code for extensibility; OpenCode and Aider for open models and
  privacy; Cline for per-step approval) but disagree on benchmark numbers, so none are quoted here
  ([openalternative](https://openalternative.co/blog/best-open-source-ai-coding-agents),
  [datacamp](https://www.datacamp.com/blog/claude-code-alternatives)).


## Claude Code, Codex and Perplexity, mechanism by mechanism (2026-11-19)

"Reverse engineering" here means reading each product's public documentation and watching what it does, then
rebuilding the mechanism in BrouCode's own code. Nothing was decompiled or copied. Sources are listed after the table;
third-party guides are marked as such where official pages were thin.

| Mechanism | Claude Code | Codex CLI | Perplexity | BrouCode now |
|---|---|---|---|---|
| Read-only vs writing | plan mode | sandbox modes: read-only, workspace-write, danger-full-access | answers only | plan, review and research turns are read-only; the controller refuses edits, commands and tests in them |
| Asking before acting | permission prompts per tool | approval policy: asks before leaving the sandbox or using the network | n/a | every edit and command; MCP calls unless allow-listed; `web_fetch` of a URL not from the results or the user |
| Project instructions | `CLAUDE.md` | `AGENTS.md`, from `~/.codex` down to the current folder, with fallback names | Spaces: custom instructions per space | `BROUCODE.md` / `AGENTS.md` / `CLAUDE.md` at the repo root |
| Web access | WebSearch / WebFetch tools | `--search`, cached or live, domain allow-lists, prompt-injection defence | multi-step "Pro Search" picked automatically | `web_search` + `web_fetch` and the `research` skill (1-3 queries, 2-4 authoritative pages, newest source for anything that changes) |
| Citations | links in prose | n/a | every claim links to its source | sources numbered in the order the model sees them; `[n]` chips link to them; source cards; **Copy answer** keeps the list |
| Untrusted pages | treated as data | prompt-injection defence for search | n/a | pages are labelled untrusted; local/private addresses refused, also after redirects; new URLs need approval, so a page cannot steer a fetch that leaks data |
| Connectors | MCP stdio and HTTP; `/mcp` signs in with OAuth | MCP servers in config | app connectors | stdio + Streamable HTTP; token headers from secrets; OAuth 2.1: 401 → RFC 9728 resource metadata → RFC 8414 server metadata → RFC 7591 registration → PKCE S256 in the browser → token with the RFC 8707 resource → refresh |
| Building things | edits in your repo | cloud tasks run a whole task in a cloud sandbox | Labs builds apps and dashboards | new project folder, `website` skill, sandboxed live preview, link-and-asset check |
| Checkpoints | `/rewind` per prompt | git-based | n/a | rewind to before any message |

What BrouCode deliberately does not copy, and why:
* **Cloud tasks / deep multi-agent research.** Both trade money and remote compute for breadth. BrouCode's target is a
  4B model on a laptop CPU, where one careful pass beats many shallow parallel ones.
* **An OS-level sandbox for every command** (Codex's workspace-write). BrouCode isolates *tests* in Podman and runs
  ad-hoc commands only after you approve each one; a per-command OS sandbox is the next step if that is not enough.
* **The OS keychain for tokens.** `secrets.json` with 0600 permissions is the standard-library version; the keychain is
  the upgrade (noted in `vault.py`).
* **The old MCP SSE transport.** Superseded by Streamable HTTP; plugin servers that still use it are skipped.

What the research changed in the design:
* MCP authorization is described as OPTIONAL in one reading of the spec and mandatory in secondary blogs. BrouCode
  supports servers with no auth, a static token, or OAuth, and only starts the OAuth flow when the server answers 401
  with metadata, so all three kinds work.
* Codex's cached-vs-live search and domain allow-lists, and Perplexity's per-claim links, led to: numbered sources kept
  for the whole session (the numbers stay stable across follow-ups), and fetches limited to URLs the search or the user
  produced unless you approve.
* Plan limits and model lists for Perplexity differ between sources, so none are quoted here.

Sources: [Perplexity help: Pro](https://perplexity.ai/help-center/en/articles/10352901-what-is-perplexity-pro),
[Perplexity review 2026](https://aiagentsquare.pages.dev/blog/perplexity-review-2026),
[Perplexity features](https://www.secondtalent.com/resources/perplexity-ai-features/),
[Codex: agent approvals and security](https://developers.openai.com/codex/agent-approvals-security.md),
[Codex sandbox modes (guide)](https://inventivehq.com/knowledge-base/openai/how-to-configure-sandbox-modes),
[Codex guide](https://blakecrosley.com/guides/codex), [Codex CLI guide](https://neura.market/ai-agents/resources/guides/codex-guide),
[OAuth 2.1 for MCP (Zuplo)](https://zuplo.com/learn/mcp/authentication/oauth-2-1),
[OAuth 2.1 for remote MCP servers](https://mcp.directory/blog/oauth-21-for-remote-mcp-servers-streamable-http-explained-2026),
[OAuth 2.1 in MCP (Composio)](https://landing.composio.dev/blog/oauth-2-1-in-mcp),
[Claude Code checkpointing](https://code.claude.com/docs/en/checkpointing), [Claude Code hooks](https://code.claude.com/docs/en/hooks-guide).
