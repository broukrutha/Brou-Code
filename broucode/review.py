"""Code review: this branch's changes (or a GitHub pull request) reviewed by the model in read-only mode.

The change is attached as a diff; the model may read the surrounding code but cannot edit anything (plan mode).
A pull request is fetched with the GitHub CLI (`gh`), which must be installed and logged in on your computer.
"""
from __future__ import annotations

import shutil
import subprocess

MAX_DIFF_CHARS = 24_000


class ReviewError(Exception):
    pass


def _run(argv: list[str], cwd: str) -> str:
    try:
        r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReviewError(f"{argv[0]} failed: {exc}") from None
    if r.returncode:
        raise ReviewError(f"`{' '.join(argv)}` failed: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def _default_base(repo: str) -> str | None:
    try:
        return _run(["git", "rev-parse", "--abbrev-ref", "origin/HEAD"], repo).strip()
    except ReviewError:
        for name in ("main", "master"):
            if subprocess.run(["git", "rev-parse", "--verify", "--quiet", name], cwd=repo, capture_output=True).returncode == 0:
                return name
    return None


def change_to_review(repo: str, base: str | None = None, pr: int | None = None) -> tuple[str, str]:
    """(what is being reviewed, its unified diff)."""
    if pr:
        if not shutil.which("gh"):
            raise ReviewError("Reviewing a pull request needs the GitHub CLI: install gh, run `gh auth login`, then try again.")
        diff = _run(["gh", "pr", "diff", str(pr)], repo)
        title = _run(["gh", "pr", "view", str(pr), "--json", "title", "-q", ".title"], repo).strip()
        label = f"pull request #{pr}: {title}"
    else:
        base = base or _default_base(repo)
        point = _run(["git", "merge-base", "HEAD", base], repo).strip() if base else "HEAD"
        if point == _run(["git", "rev-parse", "HEAD"], repo).strip():
            point, label = "HEAD", "uncommitted changes"
        else:
            label = f"the changes on this branch against {base} (committed and uncommitted)"
        diff = _run(["git", "diff", point], repo)
        untracked = _run(["git", "ls-files", "--others", "--exclude-standard"], repo).split()
        if untracked:
            label += f"; new files not yet added to git (read them if relevant): {', '.join(untracked[:20])}"
    if not diff.strip():
        raise ReviewError(f"Nothing to review: {label} has no diff.")
    return label, diff


def review_request(label: str, diff: str) -> str:
    files = sum(1 for line in diff.splitlines() if line.startswith("+++ "))
    added = sum(1 for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in diff.splitlines() if line.startswith("-") and not line.startswith("---"))
    shown = diff if len(diff) <= MAX_DIFF_CHARS else diff[:MAX_DIFF_CHARS] + "\n[diff truncated: read the remaining files directly]"
    return (f"/code-review Review {label} ({files} files, +{added} -{removed}). Look for bugs, security problems, "
            "missing or weak tests, and edge cases the change breaks. Read the code around the changes when you need "
            "context. Finish with your findings, most important first, each as: severity (high / medium / low), "
            "file:line, what is wrong, and how to fix it. If you find nothing worth changing, say so.\n\n"
            f"```diff\n{shown}\n```")


def short_label(label: str, diff: str) -> str:
    files = sum(1 for line in diff.splitlines() if line.startswith("+++ "))
    return f"Review {label.split(';')[0]} ({files} file{'s' if files != 1 else ''})"
