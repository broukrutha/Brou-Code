---
name: python-pytest
description: Python + pytest conventions: test layout, fixtures, parametrize, running a single test.
---
# Python with pytest

- Tests live in tests/test_<module>.py; test functions start with test_. Import the package the way existing tests do.
- Run one file: run_tests target `tests/test_x.py`; one test: `tests/test_x.py::test_name`.
- Use @pytest.mark.parametrize for input/expected tables, pytest.raises(Exc, match=...) for errors, tmp_path for files, and monkeypatch for env vars and time.
- Floats: compare money with round(..., 2) or pytest.approx; for exact decimal rounding use decimal.Decimal with ROUND_HALF_UP.
- Prefer `is None` / `is not None` over truthiness when 0, "" or [] are valid values.
- Keep the code compatible with the project's Python version; do not add dependencies.
