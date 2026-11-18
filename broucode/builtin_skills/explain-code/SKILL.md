---
name: explain-code
description: Explain how some code works, with file:line references, without changing anything.
---
# Explain code

1. Find the entry point the user asks about (search for the function, route, command or class).
2. Follow the flow: inputs, main steps, outputs, side effects (files, network, database), error handling.
3. Read only the line ranges you need.
4. Do not edit files and do not run commands that change anything.
5. Finish with a short explanation: one-sentence overview, then numbered steps citing `path:line`, then gotchas.
