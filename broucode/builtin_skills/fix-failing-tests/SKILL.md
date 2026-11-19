---
name: fix-failing-tests
description: Make failing tests pass for the right reason: read the failure, decide whether the code or the test is wrong, never weaken assertions.
---
# Fix failing tests

1. Run the failing test file and read the output: the assertion line, the values, and the frame in project code.
2. Decide: is the code wrong (most common) or is the test's expectation outdated? Use the test name, docstrings and the user's request as the spec.
3. Never make a test pass by deleting it, skipping it, loosening the assertion, or catching the exception.
4. Fix the cause with the smallest change. If the test really is wrong, change only that expectation and say why in the summary.
5. Re-run the same test file, then finish.
