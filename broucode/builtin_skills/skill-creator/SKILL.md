---
name: skill-creator
description: Create a new SKILL.md for this project: a focused, reusable playbook with a clear trigger description.
---
# Skill creator

1. Name: lowercase-with-dashes, describing the job (e.g. release-notes).
2. Description (one sentence): WHEN to use it and WHAT it produces. The model decides from this line alone.
3. Body: 4-8 numbered, concrete steps a small model can follow literally. Name the tools to use (search_text one word at a time, read_file, run_tests, show_diff).
4. Include the project's real commands and conventions; no generic advice.
5. Create it at .broucode/skills/<name>/SKILL.md with frontmatter:
   ---
   name: <name>
   description: <one sentence>
   ---
