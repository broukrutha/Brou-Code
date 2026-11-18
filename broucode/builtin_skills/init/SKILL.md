---
name: init
description: Create an AGENTS.md that tells coding agents how this repository works: layout, build/test commands, conventions.
---
# Create AGENTS.md

1. list_files, then read the build and config files that exist (pyproject.toml, setup.cfg, requirements*.txt, package.json, pom.xml, build.gradle, Makefile, README).
2. Work out: the language and version, how to install, how to run all tests and a single test, the lint/format tools, the main packages and what each does, and the conventions visible in the code.
3. Create AGENTS.md at the repository root (propose_patch with create=true) with these sections, kept short:
   ## Project, ## Layout, ## Commands (exact commands), ## Conventions, ## Gotchas
4. Only write what you saw in the files. If AGENTS.md already exists, improve it instead of replacing it.
