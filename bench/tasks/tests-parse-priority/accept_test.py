import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

import os, shutil, subprocess, sys
MUTANTS = {
  "no_strip": ("v = str(value).strip().lower()", "v = str(value).lower()"),
  "no_lower": ("v = str(value).strip().lower()", "v = str(value).strip()"),
  "no_raise": ('raise ValueError(f"unknown priority: {value!r}")', 'return "medium"'),
}

def _repo_tests(tmp_path, mutate=None):
    dst = tmp_path / "r"
    shutil.copytree(REPO, dst, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    if mutate:
        p = dst / "todo" / "models.py"; src = p.read_text()
        assert mutate[0] in src, "implementation was changed"
        p.write_text(src.replace(mutate[0], mutate[1]))
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"],
                          cwd=dst, capture_output=True, text=True).returncode

def test_suite_passes_on_original(tmp_path):
    assert _repo_tests(tmp_path) == 0

def test_suite_kills_mutants(tmp_path):
    for name, m in MUTANTS.items():
        assert _repo_tests(tmp_path / name, m) != 0, f"mutant {name} survived"
