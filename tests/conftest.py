import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def git_init(dest: Path) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    for cmd in (["git", "init", "-q"], ["git", "config", "core.autocrlf", "false"], ["git", "add", "-A"],
                ["git", "commit", "-q", "-m", "fixture"]):
        subprocess.run(cmd, cwd=dest, check=True, env=env, capture_output=True)


@pytest.fixture
def shop(tmp_path) -> Path:
    dest = tmp_path / "shop"
    shutil.copytree(ROOT / "fixtures" / "shop", dest, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    git_init(dest)
    return dest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("BROUCODE_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("BROUCODE_CONFIG", raising=False)
    from broucode import cli
    monkeypatch.setitem(cli.PROGRESS, "stream", None)   # `--json` commands point it at stderr, which pytest closes
