---
name: fix-bug
description: Fix a bug properly: reproduce it, find the root cause, check every caller, minimal fix, regression test, run tests.
---
# Fix a bug

1. Restate the wrong behaviour in one sentence: input, expected, actual.
2. Find the code: search_text ONE identifier or word at a time (`discount`, not `discount calculation`), or list_files and read the likely module. Read the function AND its callers.
3. Find the root cause, not the symptom. Ask: where else does the same mistake appear? Search for the same pattern (e.g. `if x:` used where `if x is not None:` was meant) and fix every occurrence the report covers.
4. Make the smallest change that fixes the cause. Do not reformat or rename unrelated code.
5. Add a regression test to the existing test file for that module. It must fail on the old code and pass on the new code. Cover the edge case from the report and the normal case next to it.
6. Run the most relevant test file, then finish (the full suite runs automatically).
7. In the finish summary, name the root cause and every file you changed.
