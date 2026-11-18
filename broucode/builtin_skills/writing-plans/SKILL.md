---
name: writing-plans
description: Turn a big request into a short plan of small, testable steps before writing code.
---
# Writing plans

1. Restate the goal in one sentence and list what is out of scope.
2. Investigate first: list_files, read the build files, find the modules involved.
3. Write a numbered plan of 3-8 steps. Each step: the files it touches, what changes, and the test that proves it.
4. Order steps so the code works (and tests pass) after every step. Put risky or unknown steps early.
5. Prefer reusing existing code over new modules; no step should be "refactor everything".
6. Finish with the plan as the summary. Do not edit files while planning.
