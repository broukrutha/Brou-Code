---
name: systematic-debugging
description: Debug by evidence, not guesses: reproduce, form one hypothesis at a time, test it, fix the root cause.
---
# Systematic debugging

1. Reproduce: find or write the smallest test or command that shows the failure. Without a repro, do not change code.
2. Read the failure carefully: the assertion values, the exception type, and the first stack frame in project code.
3. Form ONE hypothesis ("the loop stops one item early"). Find evidence for or against it: read that code path, check the values.
4. If the evidence contradicts it, drop it and form the next. Never stack speculative fixes.
5. Fix the root cause, not the symptom. Search for the same mistake elsewhere.
6. Prove it: the repro now passes, a regression test exists, and the full suite is green.
