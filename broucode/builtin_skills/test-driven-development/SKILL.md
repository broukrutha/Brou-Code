---
name: test-driven-development
description: Red-green-refactor: write a failing test that states the behaviour, make it pass with the simplest code, then clean up.
---
# Test driven development

1. Write ONE test for the next small behaviour, using the project's test style. Name it after the behaviour.
2. Run it and watch it FAIL for the right reason (an assertion, not an import error). If it passes, the test is wrong or the feature already exists.
3. Write the simplest code that makes it pass. No extra features.
4. Run the test file again; it must pass. Then run the whole suite.
5. Refactor only while everything is green: remove duplication, improve names. Re-run after each change.
6. Repeat for the next behaviour: normal case first, then edges (empty, zero, None, limits), then error paths.
