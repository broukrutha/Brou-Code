# Benchmark

## Method

* **Tasks**: 13 tasks over three fixture repos (`fixtures/shop`, `textkit`, `todo`). They cover bug fixes
  (single and multi-file), features with tests, a cross-module rename that must keep the storage format backward
  compatible, a test-only task scored by mutation testing, and pure navigation (no task prompt contains a filename).
  6 are `tune` and 7 are `heldout`. The held-out tasks were never used to tune prompts or the controller.
  Every edit-format change was motivated by `tune`-split traces (`add-truncate`, `discount-zero`).
* **Independent acceptance**: `bench/tasks/<id>/accept_test.py` runs from a directory outside the repo the agent
  edits, so the agent cannot see or modify it. A run *passes* only if the acceptance tests **and** the repo's own
  suite pass on the final tree. `tests/test_bench_tasks.py` checks that every acceptance test fails on the untouched
  fixture and passes with the reference solution replayed through the real controller (`--profile oracle`).
* **Fixed across variants**: model file (Qwen3-4B-Instruct-2507 Q4_K_M, sha256 `3605803b…c67e597`), runtime
  (llama-cpp-python 0.3.16 server, n_ctx 16384, 4 threads, batch 512), temperature 0, seed 0, max_tokens 1024,
  budgets (20 model calls, 300 s wall clock checked between calls, 3 failing test runs after edits, 4 consecutive invalid
  actions), local subprocess runner, and the host (4 vCPU Xeon @ 2.1 GHz with AMX, 16 GB, no GPU). Each run starts
  from a fresh `git init` of the same fixture revision. Variants for one task run back to back (interleaved).
* **Trials**: 1 per task × variant (CPU decode is ~6 tok/s, so a full pass takes about an hour). With n = 13 per
  variant, a difference of one or two tasks is within noise. Treat the pass rates as indicative.

## Variants

* **baseline**: edits as JSON `{"old","new"}` strings inside the tool call; decoding constrained by a JSON grammar
  (`response_format=json_object`).
* **blocks**: same controller, model and budgets. `propose_patch` sends only `{"path"}` in JSON and the code follows as raw
  SEARCH/REPLACE text, either in the same turn or the next. No JSON grammar (it would forbid text after the
  JSON); a stop sequence prevents invented tool output.
* **blocks-v1**: first attempt at *blocks*, single-turn only. Stopped after 3 tasks: the model ended its turn after the JSON
  header every time. Kept for transparency.

Controller fixes that the traces motivated were in place for **both** baseline and blocks: blank-line-tolerant
SEARCH matching, repair of unescaped Python triple quotes in JSON, and old/new key aliases. One exception:
stripping copied `N| ` line-number prefixes was added *after* this A/B and appears only in the demo trace.

## Summary

| variant | split | runs | accepted | pass % | verified-but-rejected | median wall, accepted (s) | budget stops | tokens per accepted task | model calls / run | invalid actions | patch errors | repeated reads | test time (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | tune | 6 | 1 | 17% | 2 | 70 | 2 | 65,692 | 7.3 | 3 | 4 | 3 | 2.5 |
| blocks | tune | 6 | 2 | 33% | 1 | 114 | 0 | 48,731 | 9.8 | 0 | 7 | 5 | 2.2 |
| blocks-v1 | tune | 2 | 0 | 0% | 0 | nan | 0 | inf | 9.5 | 4 | 3 | 2 | 0.0 |
| baseline | heldout | 7 | 1 | 14% | 1 | 76 | 3 | 75,350 | 8.3 | 3 | 7 | 2 | 1.9 |
| blocks | heldout | 7 | 4 | 57% | 0 | 151 | 3 | 42,008 | 13.1 | 5 | 9 | 1 | 5.0 |
| blocks-v1 | heldout | 1 | 0 | 0% | 0 | nan | 0 | inf | 8.0 | 4 | 0 | 0 | 0.0 |
| baseline | all | 13 | 2 | 15% | 3 | 73 | 5 | 70,521 | 7.8 | 6 | 11 | 5 | 4.4 |
| blocks | all | 13 | 6 | 46% | 1 | 114 | 3 | 44,249 | 11.6 | 5 | 16 | 6 | 7.2 |
| blocks-v1 | all | 3 | 0 | 0% | 0 | nan | 0 | inf | 9.0 | 8 | 3 | 2 | 0.0 |

## Per task

| split | task | category | baseline: result (wall s, calls, tokens) | blocks: result (wall s, calls, tokens) | blocks-v1: result (wall s, calls, tokens) |
|---|---|---|---|---|---|
| heldout | cart-remove | feature | PASS/verified (76, 6, 6460) | fail/budget_exhausted (313, 14, 25985) | fail/failed (56, 8, 9586) |
| heldout | inventory-negative | bugfix+test | fail/budget_exhausted (225, 20, 26995) | PASS/verified (210, 13, 21736) | - |
| heldout | priority-sort | bugfix | fail/verified (73, 7, 8481) | PASS/verified (257, 15, 28667) | - |
| heldout | rename-due | refactor-multifile | fail/repeated_action (87, 5, 5898) | fail/budget_exhausted (184, 20, 39020) | - |
| heldout | tests-parse-priority | test-addition | fail/budget_exhausted (333, 5, 7422) | fail/budget_exhausted (300, 16, 35846) | - |
| heldout | title-small-words | bugfix | fail/budget_exhausted (314, 5, 7321) | PASS/verified (93, 7, 9042) | - |
| heldout | word-count-punct | bugfix | fail/repeated_action (159, 10, 12773) | PASS/verified (75, 7, 7734) | - |
| tune | add-truncate | feature+tests | fail/budget_exhausted (502, 4, 6451) | fail/repeated_action (280, 12, 22415) | fail/repeated_action (297, 12, 22415) |
| tune | discount-zero | bugfix-multifile | fail/verified (106, 6, 8430) | fail/repeated_action (168, 10, 19155) | fail/failed (55, 7, 9939) |
| tune | overdue-excludes-done | navigation-bugfix | PASS/verified (70, 6, 6737) | PASS/verified (130, 6, 8216) | - |
| tune | slugify-dashes | bugfix | fail/budget_exhausted (336, 13, 24085) | PASS/verified (99, 10, 14391) | - |
| tune | storage-empty-file | bugfix | fail/repeated_action (183, 9, 13012) | fail/repeated_action (178, 13, 21546) | - |
| tune | tax-rounding | bugfix | fail/verified (68, 6, 6977) | fail/verified (107, 8, 11739) | - |

## Where the time went

| variant | total wall (s) | model (s) | tests (s) | controller+harness (s) | input tokens | output tokens | output tok share of model time* |
|---|---|---|---|---|---|---|---|
| baseline | 2531 | 2526 (100%) | 4.4 | 1 | 131,277 | 9,765 | 66% |
| blocks | 2394 | 2387 (100%) | 7.2 | 1 | 255,482 | 10,010 | 71% |
| blocks-v1 | 407 | 407 (100%) | 0.0 | 0 | 40,389 | 1,551 | 65% |

*estimated from the measured decode rate (~5.9 tok/s) on this host; the rest is prompt evaluation.

## Why runs stopped

| variant | stop reasons (count) |
|---|---|
| baseline | verified (5)<br>budget_exhausted: wall-clock budget (300s) exhausted (4)<br>budget_exhausted: model call budget (20) exhausted (1)<br>repeated_action: the model repeated propose_patch {"path": "todo/models.py",  (1)<br>repeated_action: the model repeated propose_patch {"path": "todo/storage.py", (1)<br>repeated_action: the model repeated propose_patch {"path": "textkit/strings.p (1) |
| blocks | verified (7)<br>budget_exhausted: wall-clock budget (300s) exhausted (2)<br>repeated_action: the model repeated propose_patch {"path": "textkit/__init__. (1)<br>repeated_action: the model repeated read_file {"path": "shop/pricing.py"} 3 t (1)<br>budget_exhausted: model call budget (20) exhausted (1)<br>repeated_action: the model repeated propose_patch {"path": "todo/storage.py", (1) |
| blocks-v1 | failed: model produced 4 invalid actions in a row (2)<br>repeated_action: the model repeated propose_patch {"path": "textkit/__init__. (1) |


## What the traces say (model-call level)

| | baseline | blocks |
|---|---|---|
| model calls | 102 | 144 |
| calls that hit max_tokens (degenerate `}}}}` / unterminated JSON) | 3, costing **701 s = 28%** of all model time | 0 |
| calls with unparseable / invalid output | 6, costing **1,013 s = 40%** of model time | 5, costing 136 s = 6% |
| model time spent in patch-writing turns | 74% | 72% |
| characters of re-typed SEARCH (`old`) text vs replacement text | 4,184 vs 9,927 | 8,562 vs 13,166 (**39%** of patch text is copied from the file) |
| repeated reads of unchanged content | 5 in 13 runs | 6 in 13 runs |
| test execution time | 4.4 s total (0.2% of wall) | 7.2 s total (0.3% of wall) |
| largest prompt in any call | 3,290 tokens | |

Decoding output tokens dominates on CPU (~5.9 tok/s decode vs ~50 tok/s prompt eval, with the llama.cpp
prefix cache reusing the append-only history). The baseline's biggest single cost was the model mis-escaping
Python `"""` docstrings inside JSON strings. Under grammar-constrained decoding that cannot be recovered and runs to
max_tokens (about 3–4 minutes per call).

## Verdicts

| change | evaluated how | result | decision |
|---|---|---|---|
| SEARCH/REPLACE blocks instead of JSON-escaped code | 13 tasks × 1 trial, interleaved A/B | pass 2/13 → **6/13**, held-out 1/7 → **4/7**; tokens per accepted task 70.5k → **44.2k (−37%)**; median wall per accepted task 73 s → 114 s (different task mix; on the one task both solved, 70 s → 130 s); +48% model calls (two-step header/blocks turns). Fisher exact p = 0.20 (all), 0.27 (held-out); McNemar exact on paired tasks 5 vs 1, p = 0.22. | **Adopted** as the default for local profiles. The token target (≥20% fewer tokens per success, no held-out drop) is met. The time target is not. The pass-rate gain is large but not statistically significant at this sample size. |
| reuse unchanged reads by content hash (`dedup_reads`) | traces only | repeated reads are <0.5 per run (~300 tokens each), under 1% of input tokens, so it cannot reach a 20% saving | not run against the model; option kept, off |
| structured failure excerpt (`failure_excerpt="structured"`) | traces + unit test | failing pytest output here is ~1–2 KB, and prompt eval is only ~30% of model time | not run against the model. Expected to matter for long Maven/Gradle logs; option kept, off |
| narrow test first, then full suite | traces | tests are 0.2–0.3% of wall time | no benefit on these fixtures (the controller already runs the full suite at `finish`) |
| completion checks (`impact_hints` + `check_requested_tests`) | 1 task × 1 trial (`discount-zero`), anecdote | both variants failed the same way: dead-code patch, budget exhausted before `finish`, so the checks never fired | inconclusive; options kept, off |

**Nondeterminism.** At temperature 0 with a fixed seed, the same blocks prompt on `discount-zero` produced different
patches in the demo run and in the completion-check run. Reused vs recomputed KV cache changes the numerics enough to
flip greedy choices. One trial per cell is therefore noisy, so repeat runs before drawing finer conclusions.

## Memory and cost

* Local server peak RSS during runs: **10.4 GB** (VmHWM 10.67 GB). Breakdown from the llama.cpp load log: weights
  2.36 GiB file-backed mmap (shared, reclaimable) + 2.37 GiB AMX-repacked copy (specific to this Xeon host; an
  i7-1255U has no AMX) + KV cache 2.25 GiB at 16k context + compute buffers 1.06 GiB + Python runtime. The largest prompt
  was 3.3k tokens, so an 8k context (KV 1.1 GiB) would have been enough for these tasks. Estimated footprint on
  the laptop: ~4.7 GB at 8k, ~5.9 GB at 16k.
* Remote cost: **not measured** (no endpoint was available). Per run the blocks variant used on average 19.7k input + 0.77k
  output tokens, so cost per task ≈ 19.7k × (input price) + 0.77k × (output price), divided by the pass rate per
  success. For a self-hosted GPU it is GPU-hour price × wall time.

## Reproduce

```powershell
# server: llama-server -m Qwen3-4B-Instruct-2507-Q4_K_M.gguf -c 16384 -t 4 --port 8080   (or llama-cpp-python)
codeagent bench --profile llamacpp --variant baseline,blocks --trials 1 --out benchesults
py benchnalyze.py benchesultsesults-*.jsonl
```
Raw results: `bench/results/ab-20261118.jsonl` (with diffs and acceptance output per run) and
`bench/results/complete-check-20261118.jsonl`.

