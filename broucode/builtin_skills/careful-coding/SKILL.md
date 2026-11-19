---
name: careful-coding
description: Think before coding, keep it simple, change only what the task needs, and define how success will be checked.
---
# Careful coding

- Think first: state your assumptions. If the request is ambiguous, pick the most likely reading and say so in the summary.
- Simplicity: the minimum code that solves the problem. No speculative features, options or abstractions.
- Surgical changes: touch only lines the task requires. Do not reformat, rename or "improve" neighbouring code.
- Match the existing style, even if you would do it differently.
- Goal-driven: before editing, decide which test or command will prove success, then run it after editing.
- If you notice an unrelated problem, mention it in the summary instead of fixing it.
