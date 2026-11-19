---
name: add-tests
description: Write focused unit tests that would catch real bugs: normal cases, edge cases, error paths, in the project's existing style.
---
# Add tests

1. Read the code under test and the existing tests first; copy their style, imports and naming.
2. For each public function, cover: one normal case; edges (empty, zero, None, negative, boundaries like 0 and 100, very large); the error path (assert the exact exception with pytest.raises / assertThrows).
3. One behaviour per test, with a name that says what it checks: `test_zero_percent_keeps_price`.
4. Assert exact values, not just "no exception". Never assert on implementation details or private names.
5. No network, no sleeping, no real clock: use tmp_path, monkeypatch, fixed dates.
6. A good test fails when the code is wrong. Picture one plausible bug and make sure some test would catch it.
7. Do not change the code under test unless the user asked for it. Run the new tests, then finish.
