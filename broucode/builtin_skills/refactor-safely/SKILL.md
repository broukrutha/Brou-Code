---
name: refactor-safely
description: Rename or restructure code without changing behaviour: find every reference, keep data formats compatible, keep tests green.
---
# Refactor safely

1. Search for EVERY reference before editing: definition, callers, tests, docs, string keys (JSON, config, CSV), and re-exports in __init__ files.
2. Change one file per edit and keep the code importable after each step.
3. Persisted data (files, JSON keys, database columns) must still load: read both the old and new names; write the new one.
4. Do not mix in behaviour changes or style clean-ups.
5. Run the full test suite before finishing. A refactor that changes behaviour is a bug.
6. In the summary, list every file touched and any compatibility shims you added.
