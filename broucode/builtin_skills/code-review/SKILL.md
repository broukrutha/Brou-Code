---
name: code-review
description: Review the current changes like a senior engineer: bugs, edge cases, security, missing tests. Report findings; edit only if asked.
---
# Code review

1. Call show_diff to see this session's changes (or read the files the user names).
2. For each change, check:
   - Correctness: off-by-one, None/empty/zero, wrong comparison, missed callers, error handling.
   - Security: injection, path traversal, secrets in code, unsafe deserialization, missing input validation.
   - Tests: is the new behaviour covered? Would a plausible bug survive the tests?
   - Simplicity: dead code, duplication, needless abstraction.
3. Rank the findings by severity. For each one give file:line, what goes wrong, a concrete input that triggers it, and the fix.
4. Do not edit files unless the user asked you to fix things. Finish with the findings as the summary.
