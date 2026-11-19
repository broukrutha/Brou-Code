---
name: typescript-node
description: TypeScript and Node conventions: strict types, async errors, module layout, tests with the project's runner.
---
# Typescript node

- Keep `strict` on. Type function boundaries explicitly; avoid `any` (use `unknown` and narrow).
- Async code: always await or return promises; handle rejections; no floating promises.
- Validate external input (request bodies, env vars) at the boundary.
- Use the project's test runner (vitest/jest/node:test); run one file with its documented command.
- Prefer named exports and small modules; keep side effects out of import time.
- Match the existing lint and format rules; do not reformat unrelated files.
