---
name: minimal-change
description: Prefer the smallest working change: reuse what exists, standard library first, no new dependencies or speculative abstractions.
---
# Minimal change

Before writing code, stop at the first rung that works:
1. Does this need to exist at all? Maybe a setting or an existing function already does it.
2. Is it already in this codebase? Search and reuse it.
3. Does the standard library do it?
4. Does the platform do it (a browser input type, a database constraint, a CLI flag)?
5. Can it be one clear line?
6. Only then write the minimum that works, plus one small test if it has logic.

Never cut input validation, error handling, security checks or accessibility to make the code shorter.
No new dependencies, base classes, config options or "future-proof" hooks nobody asked for.
