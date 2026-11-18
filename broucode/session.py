"""Session persistence and structured traces.

A session directory holds:
  state.json   - everything needed to resume (conversation, counters, patch journal,
                 original file snapshots, hashes of files the model has seen)
  trace.jsonl  - append-only events with timing and token usage
State is written atomically after every step, and *before* any file write.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import uuid
from pathlib import Path


def broucode_home() -> Path:
    return Path(os.environ.get("BROUCODE_HOME") or Path.home() / ".broucode")


def sessions_dir() -> Path:
    d = broucode_home() / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def new_session_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]


def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".state-", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


class Session:
    def __init__(self, sid: str, directory: Path, data: dict):
        self.id = sid
        self.dir = directory
        self.data = data

    @classmethod
    def create(cls, repo_root: str, task: str, base_dir: Path | None = None) -> "Session":
        sid = new_session_id()
        d = (base_dir or sessions_dir()) / sid
        d.mkdir(parents=True, exist_ok=True)
        data = {
            "id": sid, "repo_root": repo_root, "task": task, "created": time.time(), "status": "running",
            "state": "INSPECT", "messages": [], "patches": [], "originals": {}, "read_shas": {},
            "tests": [], "last_test": None, "ws_version": 0, "last_full_pass_version": None,
            "action_counts": {}, "shown_reads": {}, "fingerprint": None, "initial_git_status": [],
            "counters": {"model_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "tool_calls": 0,
                         "format_errors": 0, "consecutive_format_errors": 0, "repairs": 0, "repeated_reads": 0,
                         "test_runs": 0, "test_time_s": 0.0, "model_time_s": 0.0, "wall_s": 0.0,
                         "patches_applied": 0, "patches_rejected": 0, "patch_errors": 0, "cost_usd": 0.0},
            "unresolved": [], "stop_reason": None,
        }
        s = cls(sid, d, data)
        s.save()
        return s

    @classmethod
    def load(cls, sid: str, base_dir: Path | None = None) -> "Session":
        d = (base_dir or sessions_dir()) / sid
        with open(d / "state.json", encoding="utf-8") as fh:
            return cls(sid, d, json.load(fh))

    @classmethod
    def latest_for(cls, repo_root: str, base_dir: Path | None = None) -> "Session | None":
        base = base_dir or sessions_dir()
        candidates = []
        for p in base.glob("*/state.json"):
            try:
                with open(p, encoding="utf-8") as fh:
                    d = json.load(fh)
            except (OSError, json.JSONDecodeError):
                continue
            if os.path.normcase(d.get("repo_root", "")) == os.path.normcase(repo_root):
                candidates.append((d.get("created", 0), p.parent.name))
        if not candidates:
            return None
        return cls.load(max(candidates)[1], base)

    def save(self) -> None:
        _atomic_write_json(self.dir / "state.json", self.data)

    def trace(self, event: str, **fields) -> None:
        rec = {"t": round(time.time(), 3), "event": event, "state": self.data.get("state"), **fields}
        with open(self.dir / "trace.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, default=str) + "\n")

    @property
    def counters(self) -> dict:
        return self.data["counters"]
