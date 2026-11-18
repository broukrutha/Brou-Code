---
name: commit-message
description: Write a clear commit message for the current changes (and commit only if the user asks and approves).
---
# Commit message

1. Call show_diff to see this session's changes.
2. Write the message: a subject of at most 72 characters in the imperative mood ("Fix zero-percent discount in cart"), a blank line, then 1-4 short lines on why the change was needed and anything a reviewer should check.
3. Put the message in the finish summary.
4. Only if the user explicitly asked to commit: run_command `git add -A`, then `git commit -m "<subject>" -m "<body>"`. Both need the user's approval. Never push.
