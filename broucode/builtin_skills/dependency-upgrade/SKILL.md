---
name: dependency-upgrade
description: Upgrade a dependency safely: read the changelog, change one thing at a time, run the full suite.
---
# Dependency upgrade

1. Find where the dependency is declared and pinned, and every place the code uses it.
2. Read the changelog / migration notes between the current and target versions; list breaking changes that affect this code.
3. Upgrade one dependency at a time. Update the code for each breaking change.
4. Run the full test suite; fix failures caused by the upgrade, not by weakening tests.
5. Summarise the version change, the code changes it needed, and anything left to watch.
