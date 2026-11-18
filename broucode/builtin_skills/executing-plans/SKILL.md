---
name: executing-plans
description: Carry out a plan one step at a time, verifying each step before moving on.
---
# Executing plans

1. Take only the current step. Re-read the files it touches (they may have changed).
2. Make the change, add or update its test, run that test.
3. If the test fails, fix it before anything else. If the step turns out wrong, say so and propose a revised step instead of improvising a big change.
4. Run the full suite at the end of the step.
5. In the finish summary, say which step is done, what was verified, and anything the next step must know.
