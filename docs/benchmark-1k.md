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

`tests/test_bench_tasks.py` also checks, on every test run, that a fixed sample of generated tasks fails
before the fix and passes with it. Raw rows: `bench/results/oracle-all-20261118.jsonl`.

## Real model results

REAL_RESULTS_PLACEHOLDER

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
