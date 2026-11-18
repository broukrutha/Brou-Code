import ast
from contextlib import contextmanager
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

SUFFIX = {".py", ".java", ".md", ".txt", ".toml", ".gradle", ".xml", ".properties",
          ".js", ".jsx", ".ts", ".tsx", ".css", ".html", ".go", ".rs"}
MAX_FILE = 96_000


def git(root, *args):
    return subprocess.check_output(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
                                   timeout=10).decode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def atomic(path, data):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if path.exists():
            os.chmod(tmp, stat.S_IMODE(path.stat().st_mode))
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        if Path(git(self.root, "rev-parse", "--show-toplevel").strip()).resolve() != self.root:
            raise ValueError("Start at the Git repository root")
        names = git(self.root, "ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0")
        self.names = sorted({n for n in names if n and Path(n).suffix.lower() in SUFFIX
                             and not any(p.startswith(".") for p in Path(n).parts)})
        if len(self.names) > 5000:
            raise ValueError("Repository exceeds 5000 supported files")
        self.names = [n for n in self.names if self.safe(n)]
        if sum((self.root / n).stat().st_size for n in self.names) > 32_000_000:
            raise ValueError("Supported source files exceed 32 MB")

    def safe(self, name):
        p = self.root / name
        return (p.is_file() and p.resolve() == p and p.is_relative_to(self.root)
                and p.stat().st_size <= MAX_FILE and p.stat().st_nlink == 1
                and not any(getattr(q, "is_junction", lambda: False)()
                            for q in (p, *p.parents)))

    def path(self, name):
        if name not in self.names or not self.safe(name):
            raise ValueError(f"Unavailable workspace file {name!r}")
        return self.root / name

    def data(self, name):
        return self.path(name).read_bytes()

    def snapshot(self):
        return {n: digest(self.data(n)) for n in self.names}

    def search(self, query):
        literal = query.casefold().strip()
        if not literal:
            raise ValueError("Search requires a nonempty query")
        terms = set(re.findall(r"[^\W_]+", literal))
        found = []
        candidates = []
        for name in self.names:
            for i, line in enumerate(self.data(name).decode(errors="replace").splitlines(), 1):
                folded = line.casefold()
                if literal in folded:
                    found.append([name, i, line[:160]])
                    if len(found) == 30:
                        return found
                elif len(terms) > 1 and not found:
                    words = set(re.findall(r"[^\W_]+", folded))
                    score = len(terms & words)
                    if score >= 2:
                        candidates.append((-score, name, i, line[:160]))
                        if len(candidates) >= 60:
                            candidates = sorted(candidates)[:15]
        if found or not candidates:
            return found
        return {"match": "ranked term matches", "lines": [
            [name, i, line] for _, name, i, line in sorted(candidates)[:12]
        ]}


def preview(patch):
    return "".join(difflib.unified_diff(patch["before"].splitlines(True),
                                        patch["after"].splitlines(True),
                                        "a/" + patch["path"], "b/" + patch["path"]))


def prepare(ws, edits, seen):
    pending = []
    for edit in edits:
        name = edit["path"]
        raw = ws.data(name)
        if seen.get(name) != digest(raw) or any(p["path"] == name for p in pending):
            raise ValueError("Stale, unread or duplicate patch target")
        before = raw.decode()
        old, new = edit["old"], edit["new"]
        if "\r\n" in before:
            old, new = (s.replace("\r\n", "\n").replace("\n", "\r\n") for s in (old, new))
        if not old or before.count(old) != 1 or old == new:
            raise ValueError("Replacement needs a unique, changed anchor")
        after = before.replace(old, new, 1)
        if len(after.encode()) > MAX_FILE:
            raise ValueError("Edited file exceeds size bound")
        if name.endswith(".py"):
            try:
                ast.parse(after, filename=name)
            except (SyntaxError, RecursionError) as exc:
                raise ValueError(f"Proposed Python edit does not parse: {exc}") from exc
        pending.append(dict(path=name, before=before, after=after))
    return pending


def save(path, state):
    atomic(path, json.dumps(state, ensure_ascii=True).encode())


def reconcile(ws, state):
    now = ws.snapshot()
    expected = state["snapshot"].copy()
    for p in state["pending"] if state["phase"] == "execution" else []:
        if now.get(p["path"]) == digest(p["after"].encode()):
            expected[p["path"]] = now[p["path"]]
    if expected != now:
        raise ValueError("Workspace changed since checkpoint. Review edits and start a fresh run.")
    if state["phase"] == "execution":
        for p in state["pending"]:
            data = ws.data(p["path"])
            if data == p["after"].encode():
                continue
            if data != p["before"].encode():
                raise ValueError("Patch target changed")
            atomic(ws.path(p["path"]), p["after"].encode())
        state["snapshot"] = ws.snapshot()

@contextmanager
def workspace_lock(directory, root):
    """OS releases the advisory lock when the process exits, including after a crash."""
    key = digest(os.fsencode(Path(root).resolve()))
    with (directory / (key + ".lock")).open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            if not handle.tell():
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
