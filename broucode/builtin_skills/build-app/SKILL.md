---
name: build-app
description: Build a new multi-module application from a spec: plan milestones, scaffold, then implement and test one module at a time.
---
# Build app

1. Read the spec and write down the domain objects, the main user actions, and what "working" means for each.
2. Choose a layout that matches the repo's language: one package, one module per concern (models, storage, services, api), tests/ mirroring modules. Standard library first; no new dependencies unless asked.
3. Milestone 1: models + an in-memory store + tests. Every later milestone must keep all tests green.
4. Then one feature per milestone (e.g. accounts, posts, feed, search): write tests from the spec first, then the code.
5. Validate inputs at the boundaries (lengths, ranges, permissions) and test the error paths.
6. Keep a short README section of how to run it and the tests. Finish each milestone with what works and what is next.
