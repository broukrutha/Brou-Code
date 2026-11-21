"""Workspace access: path boundaries, bounded reads/searches, patches, atomic writes.

Everything the model asks to touch goes through this module. The model never
sees an OS path and never decides whether a path is allowed.
"""
from __future__ import annotations

import difflib
import fnmatch
import hashlib
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

PROTECTED_DIRS = {".git", ".broucode", ".hg", ".svn"}
SKIP_DIRS = PROTECTED_DIRS | {"__pycache__", ".venv", "venv", "node_modules", "target", "build",
                              ".pytest_cache", ".mypy_cache", ".idea", ".vscode", "dist", ".gradle"}
MAX_FILE_BYTES = 512_000


class PathError(Exception):
    """A path was rejected by the workspace boundary."""


class PatchError(Exception):
    """A proposed patch failed validation (reported back to the model)."""

    def __init__(self, msg: str, missing_old: str | None = None):
        super().__init__(msg)
        self.missing_old = missing_old  # the search text that was not found, for a "wrong file?" hint


class StalePatchError(Exception):
    """The file changed between proposal/approval and application."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


@dataclass
class Patch:
    id: str
    path: str                 # workspace-relative posix path
    base_sha: str             # sha of the file bytes the patch was computed against ("" = new file)
    new_sha: str
    new_bytes: bytes
    diff: str
    create: bool = False
    status: str = "proposed"  # proposed|approved|rejected|applying|applied|stale

    def to_json(self) -> dict:
        return {"id": self.id, "path": self.path, "base_sha": self.base_sha, "new_sha": self.new_sha,
                "new_text": self.new_bytes.decode("utf-8"), "diff": self.diff, "create": self.create,
                "status": self.status}

    @classmethod
    def from_json(cls, d: dict) -> "Patch":
        return cls(id=d["id"], path=d["path"], base_sha=d["base_sha"], new_sha=d["new_sha"],
                   new_bytes=d["new_text"].encode("utf-8"), diff=d["diff"], create=d.get("create", False),
                   status=d.get("status", "proposed"))


@dataclass
class ReadResult:
    path: str
    start: int
    end: int
    total_lines: int
    text: str
    sha: str


class Workspace:
    def __init__(self, root: str | os.PathLike):
        self.root = os.path.realpath(os.fspath(root))
        if not os.path.isdir(self.root):
            raise PathError(f"workspace root does not exist: {root}")
        self._norm_root = os.path.normcase(self.root)

    # ---------------------------------------------------------------- paths
    def resolve(self, rel: str, *, for_write: bool = False) -> str:
        if not isinstance(rel, str) or not rel.strip() or "\x00" in rel:
            raise PathError("path must be a non-empty string")
        p = rel.strip().replace("\\", "/")
        if p.startswith("/") or re.match(r"^[A-Za-z]:", p) or p.startswith("~"):
            raise PathError(f"absolute paths are not allowed: {rel!r}")
        joined = os.path.join(self.root, *PurePosixPath(p).parts)
        full = os.path.realpath(joined)  # follows symlinks/junctions: a link that escapes is rejected below
        try:
            inside = os.path.commonpath([os.path.normcase(full), self._norm_root]) == self._norm_root
        except ValueError:  # Windows: different drives
            inside = False
        if not inside:
            raise PathError(f"path escapes the workspace: {rel!r}")
        relparts = Path(os.path.relpath(full, self.root)).parts
        if relparts and relparts[0] in PROTECTED_DIRS:
            raise PathError(f"path is protected: {rel!r}")
        if for_write and os.path.islink(joined):
            raise PathError(f"refusing to write through a symlink: {rel!r}")
        return full

    def rel(self, full: str) -> str:
        return Path(os.path.relpath(full, self.root)).as_posix()

    # ---------------------------------------------------------------- listing
    def list_files(self, glob: str | None = None, limit: int = 300) -> list[str]:
        files = self._git_files()
        if files is None:
            files = []
            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
                for f in sorted(filenames):
                    files.append(self.rel(os.path.join(dirpath, f)))
        out = []
        for f in files:
            if any(part in SKIP_DIRS for part in PurePosixPath(f).parts):
                continue
            if glob and not (fnmatch.fnmatch(f, glob) or fnmatch.fnmatch(PurePosixPath(f).name, glob)):
                continue
            try:
                self.resolve(f)
            except PathError:
                continue  # e.g. symlink pointing outside: silently hidden
            out.append(f)
            if len(out) >= limit:
                break
        return out

    def _git_files(self) -> list[str] | None:
        try:
            r = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z"], cwd=self.root,
                               capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode != 0:
            return None
        return sorted({f for f in r.stdout.decode("utf-8", "replace").split("\0") if f and os.path.isfile(os.path.join(self.root, f))})

    def git_status(self) -> list[str]:
        try:
            r = subprocess.run(["git", "status", "--porcelain=v1", "--untracked-files=all"], cwd=self.root,
                               capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return ["(git unavailable)"]
        if r.returncode != 0:
            return ["(not a git repository)"]
        return [l for l in r.stdout.splitlines() if l.strip() and ".broucode/" not in l]

    def fingerprint(self) -> str:
        """Cheap working-tree fingerprint: path + size + mtime of every listed file."""
        h = hashlib.sha256()
        for f in self.list_files(limit=100_000):
            try:
                st = os.stat(os.path.join(self.root, f))
            except OSError:
                continue
            h.update(f"{f}\0{st.st_size}\0{st.st_mtime_ns}\n".encode())
        return h.hexdigest()

    # ---------------------------------------------------------------- reading
    def read_bytes(self, rel: str) -> bytes:
        full = self.resolve(rel)
        if not os.path.isfile(full):
            raise PathError(f"not a file: {rel!r}")
        if os.path.getsize(full) > MAX_FILE_BYTES:
            raise PathError(f"file too large to read ({os.path.getsize(full)} bytes): {rel!r}")
        with open(full, "rb") as fh:
            return fh.read()

    def file_sha(self, rel: str) -> str | None:
        try:
            return sha256_bytes(self.read_bytes(rel))
        except (PathError, OSError):
            return None

    def read_lines(self, rel: str, start: int = 1, end: int | None = None, max_lines: int = 200) -> ReadResult:
        data = self.read_bytes(rel)
        if b"\x00" in data[:4096]:
            raise PathError(f"binary file: {rel!r}")
        lines = data.decode("utf-8", "replace").splitlines()
        total = len(lines)
        start = max(1, int(start or 1))
        end = total if end in (None, 0) else min(int(end), total)
        if end - start + 1 > max_lines:
            end = start + max_lines - 1
        width = len(str(max(end, 1)))
        body = "\n".join(f"{i:>{width}}| {lines[i - 1]}" for i in range(start, end + 1)) if total else "(empty file)"
        return ReadResult(self.rel(self.resolve(rel)), start, end, total, body, sha256_bytes(data))

    def search(self, pattern: str, glob: str | None = None, max_results: int = 40) -> list[str]:
        try:
            rx = re.compile(pattern)
        except re.error:
            rx = re.compile(re.escape(pattern))
        per_file: list[list[str]] = []
        total = 0
        for f in self.list_files(glob=glob, limit=5000):
            try:
                data = self.read_bytes(f)
            except (PathError, OSError):
                continue
            if b"\x00" in data[:4096]:
                continue
            found = [f"{f}:{n}: {line.strip()[:160]}" for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1)
                     if rx.search(line)]
            if found:
                per_file.append(found)
                total += len(found)
                if total >= max_results * 25:  # enough to choose from; don't read a huge repo for one search
                    break
        if total <= max_results:
            return [h for found in per_file for h in found]
        # too many: take them round-robin, so many files show up instead of every line of the first one
        take = [0] * len(per_file)
        picked = 0
        while picked < max_results:
            for i, found in enumerate(per_file):
                if take[i] < len(found) and picked < max_results:
                    take[i] += 1
                    picked += 1
        return [h for i, found in enumerate(per_file) for h in found[:take[i]]]

    # ---------------------------------------------------------------- patches
    def build_patch(self, patch_id: str, rel: str, edits: list[dict], create: bool = False) -> Patch:
        full = self.resolve(rel, for_write=True)
        relp = self.rel(full)
        exists = os.path.isfile(full)
        if create:
            if exists:
                raise PatchError(f"{relp} already exists; edit it instead of create=true "
                                 "(an edit with an empty SEARCH/'old' adds the new code at the end of the file)")
            if len(edits) != 1 or str(edits[0].get("old") or "").strip():   # a blank line left in SEARCH still means "empty"
                raise PatchError("create=true needs exactly one edit with old=\"\" and new=<file content>")
            old_bytes = b""
            text = ""
            newline = "\n"
        else:
            if not exists:
                raise PatchError(f"{relp} does not exist (use create=true for a new file)")
            old_bytes = self.read_bytes(relp)
            text = old_bytes.decode("utf-8")
            newline = "\r\n" if "\r\n" in text else "\n"
        new = text
        line_edits = [e for e in edits if "start_line" in e]
        if line_edits:
            if create:
                raise PatchError("create=true takes old=\"\", not start_line/end_line")
            new = _apply_line_edits(text, line_edits, newline, relp)
            edits = [e for e in edits if "start_line" not in e]
        for i, e in enumerate(edits, 1):
            old_s, new_s = e.get("old", ""), e.get("new", "")
            if newline == "\r\n":  # model writes \n; keep the file's Windows line endings
                old_s = old_s.replace("\r\n", "\n").replace("\n", "\r\n")
                new_s = new_s.replace("\r\n", "\n").replace("\n", "\r\n")
            if create:
                new = new_s
                continue
            if not old_s:  # an empty 'old' on an existing file appends (small models add tests this way)
                if not new_s.strip():
                    raise PatchError(f"edit {i}: both 'old' and 'new' are empty")
                body = new_s if new_s.endswith(("\n", "\r\n")) else new_s + newline
                new = new + ("" if not new or new.endswith("\n") else newline) + body
                continue
            count = new.count(old_s)
            if count == 0 and _LINENO.search(old_s):
                # the model copied read_file's "N| " prefixes; they are our artifact, never file content
                old_s, new_s = _strip_linenos(old_s), _strip_linenos(new_s)
                count = new.count(old_s)
            if count == 0:
                lenient = lenient_replace(new, old_s, new_s, newline)
                if lenient is None:
                    lenient = reindent_replace(new, old_s, new_s, newline)
                if lenient is None:
                    hint = _closest_hint(new, old_s)
                    raise PatchError(f"edit {i}: 'old' text not found in {relp}. Copy it exactly from read_file output "
                                     f"(without line-number prefixes).{hint}", missing_old=old_s)
                new = lenient
                continue
            if count > 1:
                raise PatchError(f"edit {i}: 'old' text occurs {count} times in {relp}; include more surrounding lines")
            new = new.replace(old_s, new_s, 1)
        if create and not new.endswith(("\n",)):
            new += "\n"
        if new == text:
            raise PatchError("patch makes no change")
        if relp.endswith(".py"):
            try:
                compile(new.removeprefix("\ufeff"), relp, "exec")   # a UTF-8 BOM (Windows editors) is valid Python
            except SyntaxError as exc:
                bad = new.splitlines()[exc.lineno - 1].strip() if exc.lineno and exc.lineno <= len(new.splitlines()) else ""
                if bad in ("=======", "<<<<<<< SEARCH", ">>>>>>> REPLACE"):   # a block marker inside the code: say so plainly
                    raise PatchError(f"patch would leave {relp} with the line {bad!r} at line {exc.lineno}: a SEARCH/REPLACE block "
                                     "has exactly one ======= line. Send one block: <<<<<<< SEARCH, the old text (empty for a "
                                     "new file), =======, only the final new text, >>>>>>> REPLACE.") from None
                raise PatchError(f"patch would leave {relp} with a SyntaxError at line {exc.lineno}: {exc.msg}") from None
        new_bytes = new.encode("utf-8")
        diff = "".join(difflib.unified_diff(
            text.replace("\r\n", "\n").splitlines(keepends=True), new.replace("\r\n", "\n").splitlines(keepends=True),
            fromfile="/dev/null" if create else f"a/{relp}", tofile=f"b/{relp}"))
        return Patch(patch_id, relp, sha256_bytes(old_bytes) if exists else "", sha256_bytes(new_bytes), new_bytes,
                     diff, create)

    def patch_state(self, patch: Patch) -> str:
        """'applied' | 'unapplied' | 'conflict' by comparing the file on disk with the patch hashes."""
        full = self.resolve(patch.path, for_write=True)
        if not os.path.exists(full):
            return "unapplied" if patch.create else "conflict"
        cur = sha256_bytes(open(full, "rb").read())
        if cur == patch.new_sha:
            return "applied"
        if cur == patch.base_sha:
            return "unapplied"
        return "conflict"

    def apply_patch(self, patch: Patch) -> str:
        """Write the patch iff the on-disk file still matches its base. Idempotent."""
        state = self.patch_state(patch)
        if state == "applied":
            return "already_applied"
        if state == "conflict":
            raise StalePatchError(f"{patch.path} changed since the patch was proposed; not applied")
        self.write_atomic(patch.path, patch.new_bytes)
        return "applied"

    def write_atomic(self, rel: str, data: bytes) -> None:
        """temp file + fsync + rename: readers never see a half-written file."""
        full = self.resolve(rel, for_write=True)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".broucode-", dir=os.path.dirname(full))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            if os.path.exists(full):
                try:
                    os.chmod(tmp, os.stat(full).st_mode & 0o7777)
                except OSError:
                    pass
            os.replace(tmp, full)  # atomic on POSIX and Windows (same volume)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise


_LINENO = re.compile(r"^ *\d+\| ?", re.M)


def _apply_line_edits(text: str, edits: list[dict], newline: str, relp: str) -> str:
    """Replace whole line ranges (1-based, inclusive). end_line = start_line - 1 inserts before start_line.
    All ranges refer to the same original version, so apply bottom-up and refuse overlaps."""
    lines = text.splitlines(keepends=True)
    spans = []
    for e in edits:
        a = e["start_line"]
        b = e.get("end_line", a)
        if not isinstance(a, int) or not isinstance(b, int) or not (1 <= a <= b + 1 <= len(lines) + 1):
            raise PatchError(f"line range {a}-{b} is outside {relp} (1-{len(lines)}); end_line = start_line - 1 inserts")
        spans.append((a, b, e.get("new", "")))
    spans.sort(reverse=True)
    for (a, b, _), (a2, b2, _) in zip(spans[1:], spans):
        if b >= a2 or (a == a2 and b < a):
            raise PatchError(f"line ranges {a}-{b} and {a2}-{b2} overlap; merge them into one edit")
    for a, b, new_s in spans:
        new_s = _strip_linenos(new_s).replace("\r\n", "\n")
        if new_s and not new_s.endswith("\n"):
            new_s += "\n"
        if newline == "\r\n":
            new_s = new_s.replace("\n", "\r\n")
        if b == len(lines) and lines and not lines[-1].endswith("\n") and new_s:
            if a > b:                      # appending after a last line that has no line break: give it one
                lines[-1] += newline
            new_s = new_s[:-len(newline)]  # keep a file that had no final newline that way
        lines[a - 1:b] = [new_s]
    return "".join(lines)


def _shift(text: str, delta: int) -> str | None:
    """Add (or remove) `delta` leading spaces on every non-blank line; None if a line lacks them."""
    out = []
    for line in text.split("\n"):
        if not line.strip():
            out.append(line)
        elif delta >= 0:
            out.append(" " * delta + line)
        elif line.startswith(" " * -delta):
            out.append(line[-delta:])
        else:
            return None
    return "\n".join(out)


def reindent_replace(content: str, old: str, new: str, newline: str = "\n") -> str | None:
    """The model quoted the right lines at the wrong indentation (a common small-model slip). Shift `old` and
    `new` by the same number of spaces when that makes `old` match exactly once; the relative structure is kept."""
    first = next((line for line in old.split("\n") if line.strip()), None)
    if first is None:
        return None
    pad = len(first) - len(first.lstrip(" "))
    for file_pad in sorted({len(line) - len(line.lstrip(" ")) for line in content.split("\n") if line.strip() == first.strip()}):
        o, n = _shift(old, file_pad - pad), _shift(new, file_pad - pad)
        if file_pad == pad or o is None or n is None:
            continue
        if content.count(o) == 1:
            return content.replace(o, n, 1)
        loose = lenient_replace(content, o, n, newline)   # also tolerate collapsed blank lines
        if loose is not None:
            return loose
    return None


def _strip_linenos(text: str) -> str:
    lines = text.split("\n")
    nonblank = [l for l in lines if l.strip()]
    if nonblank and sum(bool(_LINENO.match(l)) for l in nonblank) >= max(1, len(nonblank) // 2):
        return "\n".join(_LINENO.sub("", l, count=1) for l in lines)
    return text


def lenient_replace(content: str, old: str, new: str, newline: str = "\n") -> str | None:
    """Fallback when `old` is not an exact substring: match ignoring blank lines and trailing
    whitespace (models often collapse PEP 8 double blank lines). The non-blank lines of `old` must
    match exactly one place, in order and with the same indentation. Only the lines that differ
    between `old` and `new` are replaced, so the file's own blank-line layout is kept elsewhere."""
    f = content.split(newline)
    o = old.replace("\r\n", "\n").split("\n")
    n = new.replace("\r\n", "\n").split("\n")
    o_nb = [i for i, l in enumerate(o) if l.strip()]
    f_nb = [i for i, l in enumerate(f) if l.strip()]
    if not o_nb:
        return None
    seq = [o[i].rstrip() for i in o_nb]
    fseq = [f[i].rstrip() for i in f_nb]
    hits = [k for k in range(len(fseq) - len(seq) + 1) if fseq[k:k + len(seq)] == seq]
    if len(hits) != 1:
        return None
    fmap = {oi: f_nb[hits[0] + j] for j, oi in enumerate(o_nb)}
    # common prefix / suffix lines between old and new (they need no change)
    p = 0
    while p < min(len(o), len(n)) and o[p].rstrip() == n[p].rstrip():
        p += 1
    s = 0
    while s < min(len(o), len(n)) - p and o[-1 - s].rstrip() == n[-1 - s].rstrip():
        s += 1
    pre = [i for i in o_nb if i < p]
    suf = [i for i in o_nb if i >= len(o) - s]
    core = [i for i in o_nb if p <= i < len(o) - s]
    n_core = [i for i in range(p, len(n) - s) if n[i].strip()]
    if core:  # replace exactly the changed non-blank lines; surrounding file layout untouched
        f_start, f_end = fmap[core[0]], fmap[core[-1]] + 1
        n_start, n_end = (n_core[0], n_core[-1] + 1) if n_core else (p, p)
        return newline.join(f[:f_start] + n[n_start:n_end] + f[f_end:])
    if pre:
        f_start, n_start = fmap[pre[-1]] + 1, pre[-1] + 1
    else:
        f_start, n_start = fmap[o_nb[0]], next((i for i, l in enumerate(n) if l.strip()), 0)
    if suf:
        f_end, n_end = fmap[suf[0]], suf[0] - len(o) + len(n)
    else:
        f_end = fmap[o_nb[-1]] + 1
        n_end = max((i for i, l in enumerate(n) if l.strip()), default=-1) + 1
    if f_end < f_start or n_end < n_start:
        return None
    return newline.join(f[:f_start] + n[n_start:n_end] + f[f_end:])


def _closest_hint(haystack: str, needle: str) -> str:
    first = next((l.strip() for l in needle.splitlines() if l.strip()), "")
    if not first:
        return ""
    lines = haystack.splitlines()
    match = difflib.get_close_matches(first, [l.strip() for l in lines], n=1, cutoff=0.6)
    if not match:
        return ""
    stripped = [l.strip() for l in lines]
    idx = stripped.index(match[0]) + 1
    hint = f" Closest line is {idx}: {match[0]!r}."
    # small models usually quote from memory: name the concrete mistake and the safe way out
    want = next(l for l in needle.splitlines() if l.strip())
    pad_n, pad_f = len(want) - len(want.lstrip()), len(lines[idx - 1]) - len(lines[idx - 1].lstrip())
    if pad_n != pad_f:
        hint += f" Your quoted text is indented {pad_n} spaces; that line has {pad_f}."
    invented = next((l.strip() for l in needle.splitlines() if l.strip() and l.strip() not in stripped), None)
    if invented and invented != first:
        hint += f" This quoted line is not in the file at all: {invented[:80]!r}."
    return hint + " Safer: quote only 1-3 lines copied exactly from your latest read_file, and repeat them in the replacement around the new code."


def session_diff(ws: Workspace, originals: dict[str, str | None]) -> str:
    """Diff of everything this session changed, relative to the content the session first saw.

    `originals` maps path -> original text (None if the session created the file). Using the
    session's own snapshot (not HEAD) keeps pre-existing user edits out of the agent's diff.
    """
    chunks = []
    for rel, before in sorted(originals.items()):
        try:
            after = ws.read_bytes(rel).decode("utf-8").replace("\r\n", "\n")
        except (PathError, OSError):
            after = ""
        b = (before or "").replace("\r\n", "\n")
        if b == after:
            continue
        chunks.append("".join(difflib.unified_diff(b.splitlines(True), after.splitlines(True),
                                                   fromfile="/dev/null" if before is None else f"a/{rel}",
                                                   tofile=f"b/{rel}")))
    return "".join(chunks)
