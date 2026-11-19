---
name: verification-before-completion
description: Before saying 'done', prove it: re-read the request, check every part is addressed, run the checks.
---
# Verification before completion

1. Re-read the user's request word by word and list every requirement (fix X, add a test, update docs, keep Y working).
2. For each requirement, point to the change that satisfies it. Missing one? Do it now.
3. Run the tests that cover the change, then the full suite. Read the output; a passing count of 0 tests is not a pass.
4. Check edge cases the request implies (zero, empty, None, both code paths, every caller of a changed function).
5. Look at the full diff (show_diff): no debug prints, no unrelated edits, no commented-out code.
6. Only then finish, and say exactly what was verified and what was not.
