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

RESULTS_PLACEHOLDER
