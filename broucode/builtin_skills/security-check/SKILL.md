---
name: security-check
description: Find and fix common security bugs: injection, path traversal, secrets, unsafe deserialization, missing validation.
---
# Security check

Look for, in priority order:
1. Injection: SQL built with string formatting (use parameters), shell commands built from input (use argument lists, no shell=True), template injection.
2. Path traversal: user input joined into file paths without resolving and checking it stays inside the allowed folder.
3. Secrets: API keys, passwords or tokens in code or tests (move them to environment variables).
4. Unsafe deserialization: pickle/yaml.load/ObjectInputStream on untrusted data (use json or a safe loader).
5. Missing validation: unchecked lengths, ranges and types at trust boundaries; error messages that leak internals.
For each finding: file:line, how it is exploited, and the minimal fix. Fix only what the user asked for, add a test that proves the fix, then run the tests.
