---
name: performance-profiling
description: Speed up slow code: measure, find the hot spot, fix the algorithm or I/O, measure again.
---
# Performance profiling

1. Reproduce the slowness with a repeatable benchmark or a timed test.
2. Profile (cProfile / py-spy, JFR / async-profiler, browser devtools) to find where the time goes.
3. Fix the biggest cost first: O(n^2) loops over large inputs, repeated I/O or queries inside loops, missing indexes, needless copies.
4. Keep behaviour identical: the tests must pass before and after.
5. Report before/after numbers from the same benchmark.
