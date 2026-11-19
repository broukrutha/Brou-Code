# BrouCode-1K: 1,114 verified coding tasks

A large, reproducible benchmark for coding agents, built the way large public benchmarks are scaled:
take real applications with good test suites, inject one realistic bug at a time, and keep only the bugs
the tests catch. Every task has a hidden acceptance suite the agent cannot see or edit, and every task is
proven solvable by replaying a reference fix through the full agent pipeline.

## What is in it

| Group | Tasks | What the agent gets | How it is judged |
|---|---|---|---|
| **small** | 25 | a bug report about `shop`, `textkit` or `todo` (≈150 lines each) | the app's full original test suite |
| **large** | 752 | a bug report about `photogram` (Instagram-like), `tunebox` (Spotify-like) or `marketlane` (Amazon-like store), each 600–1,200 lines, 7–9 modules | the app's full original test suite |
| **hard** | 320 | **two** bug reports at once, bugs in different modules of a large app (each pair verified together) | the app's full original test suite |
| **feature** | 4 | build a feature: 24-hour stories, pinned posts, queue removal, gift cards at checkout | hand-written acceptance tests |
| **tune / heldout** | 13 | the original hand-written tasks (bug fixes, refactors, tests, navigation) | hand-written acceptance tests |
| **total** | **1,114** | | |

### The three big apps

| App | Like | Modules | Tests | What is in it |
|---|---|---|---|---|
| `fixtures/photogram` | Instagram | 9 | 98 | accounts and blocking, follow graph with private accounts and requests, posts, likes, comments, home feed with pagination, explore, hashtag and user search, trending tags, DMs with unread counts, a JSON request router |
| `fixtures/tunebox` | Spotify | 7 | 62 | catalogue search with ranking, albums, top tracks, playlists with collaborators, dedupe and clean versions, a play queue with repeat modes, shuffle and play-next, recommendations, a daily mix, listening stats, streaks and "wrapped" |
| `fixtures/marketlane` | Amazon-style store | 7 | 55 | catalogue search, filters and sorting, ratings, a cart with stock and per-item limits, save-for-later, coupons (percent, fixed, free shipping, category, expiry, single use), shipping tiers and delivery dates, checkout with tax, order lifecycle, cancellation and revenue |

### How a generated task is made (`bench/generate.py`)

1. Parse every module and enumerate single-site bugs a developer could plausibly write:

| Kind | Example | Tasks |
|---|---|---|
| comparison boundary or direction | `<` → `<=`, `>=` → `<`, `is None` → `is not None`, `in` → `not in` | 179 |
| off-by-one constant | `limit=5` → `6`, `86400` → `86399` | 154 |
| forgotten step | a `discard(...)`, `append(...)` or `x.y = ...` statement removed | 103 |
| inverted condition | `if X:` → `if not (X):` | 95 |
| wrong call | `min` ↔ `max`, swapped arguments, a dropped `.lower()` / `.strip()` | 81 |
| missing guard | a `raise` replaced by `pass` | 52 |
| logic | `and` ↔ `or`, a dropped `not`, `True` ↔ `False` | 82 |
| arithmetic | `+` ↔ `-` | 31 |
| two bugs at once | any two of the above in different modules | 320 |

2. Run the app's whole test suite against each candidate (1,218 candidates). Keep it only if tests **fail**:
   bugs no test notices, bugs that crash collection, and bugs that hang are all discarded. At most 12 per function.
3. Hide the failing tests from the repository the agent sees, so its visible suite is green. The prompt is a
   plain-language bug report made from those tests' docstrings, with no file names. For example:
   *"Bug report: Unfollowing a user removes their posts from your feed. That is not what happens now. Find the
   cause, fix it, add a regression test, and run the tests."*
4. Acceptance runs the app's **original** test files from a separate folder against the agent's code. The agent's
   own visible suite must also pass.

Everything is deterministic (seed 20261118): `python bench/generate.py` regenerates the same 1,097 tasks.

## Integrity: all 1,114 tasks run end to end

`broucode bench --suite all --profile oracle --workers 4` replays a reference fix for every task through the
real controller: repo preparation, agent loop, patch validation and approval, hash-checked writes, test runs,
the controller's full-suite verification, and hidden acceptance. It finishes in about 12 minutes on 4 CPU cores.

| Group | Tasks | Passed |
|---|---|---|
| tune / heldout | 13 | 13 |
| feature | 4 | 4 |
| small | 25 | 25 |
| large | 752 | 752 |
| hard | 320 | 320 |
| **all** | **1,114** | **1,114 (100%)** |

Re-validated on 2026-11-19 after the regression-test rule and the search change: still **1,114 / 1,114**. The reference
fixes change source files only, so every replay now also receives the two "add a test that fails on the old code"
reminders before it finishes (6.6 model calls per run instead of 4.6). Acceptance is unaffected. Re-validated again after the repo map, rewind, hooks and edit repairs: **1,114 / 1,114**
(15.6k tokens per run: the map rides along in every prompt; llama.cpp's prompt cache makes that cost mostly a slower
first call).

`tests/test_bench_tasks.py` also checks, on every test run, that a fixed sample of generated tasks fails
before the fix and passes with it. Raw rows: `bench/results/oracle-all-20261118.jsonl`.

## Real model results

Qwen3-4B-Instruct-2507 Q4_K_M on 4 CPU cores (llama-cpp-python 0.3.16), `edit_format = "blocks"`, the same fixed
budgets as the earlier A/B (20 model calls, 300 s checked between calls, 3 failing test runs), **one** stratified sample of
18 tasks (3 per group, seed 3), one trial each, about 75 minutes in total. The CPU decodes at about 6 tokens per second,
so running the whole suite with this setup would take days. Use a GPU endpoint and `--workers` for that.

**Result: 2/18 accepted (11%; 95% Wilson interval 3–33%).**

| Group | Tasks | Accepted | Verified by the controller but rejected by hidden tests | Budget stops | Other |
|---|---|---|---|---|---|
| tune | 3 | 0 | 2 | 1 | 0 |
| heldout | 3 | 2 | 0 | 1 | 0 |
| feature | 3 | 0 | 1 | 1 | 1 |
| small | 3 | 0 | 0 | 0 | 3 |
| large | 3 | 0 | 1 | 2 | 0 |
| hard | 3 | 0 | 3 | 0 | 0 |

What the traces show:

* **"Verified" is not "fixed" when no test covers the bug** (7 of 18 runs). Generated tasks hide the tests that
  catch the bug, so the visible suite is already green. The model makes a plausible change, the suite stays green, and
  the controller's full-suite check passes, but the hidden tests still fail. This is the same gap as the discount demo,
  measured at scale. It is the best-justified next improvement, and it is now implemented as the **`prove_fix`**
  option (variant `blocks+prove`, not yet measured with the real model): a new or changed test must *fail* on the
  original code and pass on the fix before BrouCode accepts "done". This is the fail-to-pass rule the large public
  benchmarks use. **Since 2026-11-19 it is on automatically whenever the request asks for a regression test**
  (all generated tasks do), and a fix that still is not proven after two reminders is reported under *unresolved*.
  A real-world run showed why: the 4B model's discount "fix" was dead code, the visible suite stayed green, and
  without this rule the result read *verified*.
* **Feature tasks on 600–1,200-line apps do not fit a 300-second CPU budget** for a 4B model. Writing one patch of
  40–60 lines takes 1–3 minutes at 6 tokens per second.
* **A benchmark defect, found by this run and fixed:** the three small-tier tasks had bug reports made from tests
  without docstrings ("Bug report: Add and remove."). The model searched that phrase until the repeated-action guard
  stopped it. The small apps' tests now have docstrings, the suite was regenerated, and all tasks were re-validated
  with the oracle (below).
* Run-to-run variance is real. `slugify-dashes` passed in the earlier A/B and failed here. With one trial per task,
  treat per-task results as anecdotes and only the totals as signal.

Raw rows, including each run's diff: `bench/results/real-sample18-20261118.jsonl`.

### Re-run on 2026-11-19 (same 18 tasks, model, budgets and seed)

Since the first run: requests that ask for a regression test must prove it (a test that fails on the old code), the
"text not found" hint names the concrete mistake, search spreads its hits across files, and the small apps' bug
reports were fixed (a benchmark defect, so part of the small-tier gain is the benchmark, not the agent).

| Group | Accepted 11-18 | Accepted 11-19 | "Verified" but rejected by hidden tests 11-18 → 11-19 |
|---|---|---|---|
| tune | 0/3 | 0/3 | 2 → 0 |
| heldout | 2/3 | 1/3 | 0 → 1 |
| feature | 0/3 | 0/3 | 1 → 0 |
| small | 0/3 | **3/3** | 0 → 0 |
| large | 0/3 | 1/3 | 1 → 0 |
| hard | 0/3 | 0/3 | 3 → 0 |
| **all** | **2/18 (11%)** | **5/18 (28%; 95% CI 12–51%)** | **7 → 1** |

The main change is honesty: runs that used to end *verified* with a wrong fix now end *out of budget* while BrouCode
asks for a test that fails on the old code. Within a 300-second CPU budget that does not turn into more accepted
tasks; with a faster endpoint the model would get the extra turns it needs. Outside the small tier the count is
level (2 → 2), and `title-small-words` passed before and failed now: one trial per task is noisy.
Raw rows: `bench/results/real-sample18-20261119.jsonl`.

## Run it yourself

```powershell
# validate the whole suite (no model needed)
broucode bench --suite all --profile oracle --workers 4 --quiet

# a stratified sample with your local model (same number of tasks from each group)
broucode bench --suite all --sample 30 --profile local --variant blocks

# everything, against a GPU / hosted endpoint that serves requests in parallel
broucode bench --suite all --profile remote --allow-remote --variant blocks --workers 16 --quiet

# then
py bench\analyze.py bench\results\results-*.jsonl
```

On a laptop CPU a 4B model needs about 2–5 minutes per task, so the full suite is a multi-day run there. With a
GPU endpoint and `--workers 16` it is a few hours.
