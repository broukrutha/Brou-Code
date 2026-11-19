---
name: webapp-testing
description: Test a web app end to end with Playwright: start the server, drive real user flows, assert what users see.
---
# Webapp testing

1. Start the app (or use the test server fixture) and wait for it to be ready before testing.
2. Write flows the way a user acts: go to a page, fill fields by label, click buttons by role/name, assert visible text.
3. Prefer getByRole / getByLabel over CSS selectors; avoid fixed sleeps, wait for conditions instead.
4. Cover the critical paths: sign in, the main create/edit/delete flow, an error message, and a mobile viewport.
5. Capture a screenshot or trace on failure to see what happened.
6. Keep tests independent: each sets up its own data.
