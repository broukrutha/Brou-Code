"""Test execution. Tests run repository code, so they are treated as untrusted.

Modes:
  podman/docker - default for real use: no network, repo mounted read-only, CPU/mem/pid limits.
  local         - subprocess in the repo with a scrubbed environment (weaker isolation; used
                  in CI and when no container runtime exists). Chosen explicitly in config.
The model can choose only a *target* (a path or pytest node id inside the workspace); the command
itself comes from configuration.
"""
from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass

from .workspace import PathError, Workspace

SECRET_ENV = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|PROXY|AUTH)", re.I)


@dataclass
class TestResult:
    command: list[str]
    target: str
    exit_code: int
    duration_s: float
    output: str          # bounded (head + tail)
    timed_out: bool = False
    truncated: bool = False

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def to_json(self) -> dict:
        return {"command": self.command, "target": self.target, "exit_code": self.exit_code,
                "duration_s": round(self.duration_s, 3), "timed_out": self.timed_out, "passed": self.passed}


class Runner:
    def __init__(self, ws: Workspace, test_command: list[str], mode: str = "local", image: str = "",
                 timeout_s: int = 120, max_output_bytes: int = 64_000, container_bin: str | None = None,
                 extra_container_args: list[str] | None = None):
        self.ws = ws
        self.test_command = list(test_command)
        self.mode = mode
        self.image = image
        self.timeout_s = timeout_s
        self.max_output_bytes = max_output_bytes
        self.container_bin = container_bin or ("podman" if mode == "podman" else "docker")
        self.extra_container_args = extra_container_args or []

    # ------------------------------------------------------------ commands
    def validate_target(self, target: str | None) -> str:
        target = (target or "").strip()
        if not target:
            return ""
        if target.startswith("-") or any(c in target for c in ";|&$`<>\n\"'"):
            raise PathError(f"invalid test target: {target!r}")
        path = target.split("::", 1)[0]
        self.ws.resolve(path)  # must exist inside the workspace
        if not os.path.exists(os.path.join(self.ws.root, path)):
            raise PathError(f"test target does not exist: {path!r}")
        return target

    @staticmethod
    def target_class(target: str) -> str:
        """Java: src/test/java/com/acme/FooTest.java[::method] -> com.acme.FooTest[#method]."""
        path, _, method = target.partition("::")
        for root in ("src/test/java/", "src/main/java/"):
            if root in path:
                path = path.split(root, 1)[1]
        cls = path.removesuffix(".java").replace("/", ".")
        return cls + (f"#{method}" if method else "")

    def build_command(self, target: str) -> list[str]:
        cmd: list[str] = []
        for part in self.test_command:
            if part in ("{target}", "{target_class}"):
                if target:
                    cmd.append(target if part == "{target}" else self.target_class(target))
            elif "{target" in part:
                if target:  # e.g. -Dtest={target_class}; dropped entirely for a full-suite run
                    cmd.append(part.replace("{target_class}", self.target_class(target)).replace("{target}", target))
            else:
                cmd.append(part)
        if self.mode == "local" and cmd and cmd[0] in ("python", "python3", "py"):
            cmd[0] = sys.executable
        if self.mode in ("podman", "docker"):
            mount = f"{self.ws.root}:/work:ro" + (",Z" if self.mode == "podman" and os.name != "nt" else "")
            cmd = [self.container_bin, "run", "--rm", "--network=none", "--memory=2g", "--cpus=2",
                   "--pids-limit=256", "--tmpfs", "/tmp", "-e", "PYTHONDONTWRITEBYTECODE=1",
                   "-v", mount, "-w", "/work", *self.extra_container_args, self.image, *cmd]
        return cmd

    def available(self) -> tuple[bool, str]:
        if self.mode in ("podman", "docker"):
            exe = shutil.which(self.container_bin)
            if not exe:
                return False, f"{self.container_bin} not found on PATH"
            return True, exe
        return True, "local subprocess (no container isolation)"

    # ------------------------------------------------------------ execution
    def run(self, target: str | None = None) -> TestResult:
        target = self.validate_target(target)
        return self._exec(self.build_command(target), target)

    def run_argv(self, argv: list[str]) -> TestResult:
        """An approved ad-hoc command (run_command tool): runs in the repo on this machine, no shell,
        with the same timeout, output bound and scrubbed environment as tests."""
        if argv and argv[0] in ("python", "python3", "py") and self.mode == "local":
            argv = [sys.executable, *argv[1:]]
        return self._exec(list(argv), "", label="command")

    def _exec(self, cmd: list[str], target: str, label: str = "test command") -> TestResult:
        env = self._scrubbed_env()
        start = time.monotonic()
        timed_out = False
        with tempfile.TemporaryFile() as out:
            kwargs: dict = {}
            if os.name == "nt":
                kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
            else:
                kwargs["start_new_session"] = True
            try:
                proc = subprocess.Popen(cmd, cwd=self.ws.root, stdout=out, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, env=env, **kwargs)
            except OSError as exc:
                return TestResult(cmd, target, 127, 0.0, f"could not start {label}: {exc}")
            try:
                code = proc.wait(timeout=self.timeout_s)
            except subprocess.TimeoutExpired:
                timed_out = True
                self._kill_tree(proc)
                code = -9
            except KeyboardInterrupt:
                self._kill_tree(proc)
                raise
            duration = time.monotonic() - start
            size = out.tell()
            out.seek(0)
            if size > self.max_output_bytes:
                half = self.max_output_bytes // 2
                head = out.read(half)
                out.seek(size - half)
                tail = out.read()
                text = (head.decode("utf-8", "replace") + f"\n... [{size - 2 * half} bytes omitted] ...\n"
                        + tail.decode("utf-8", "replace"))
                truncated = True
            else:
                text = out.read().decode("utf-8", "replace")
                truncated = False
        if timed_out:
            text += f"\n[broucode] {label} timed out after {self.timeout_s}s and was killed"
        return TestResult(cmd, target, code, duration, text, timed_out, truncated)

    def _scrubbed_env(self) -> dict:
        keep = {}
        for k, v in os.environ.items():
            # GIT_CONFIG_COUNT/KEY_n/VALUE_n must go together (dropping only KEY_n breaks git), and may carry tokens
            if SECRET_ENV.search(k) or k.startswith("GIT_CONFIG_"):
                continue
            keep[k] = v
        keep["PYTHONDONTWRITEBYTECODE"] = "1"
        keep.pop("PYTHONPATH", None)
        return keep

    @staticmethod
    def _kill_tree(proc: subprocess.Popen) -> None:
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


# ------------------------------------------------------------------ excerpts
def excerpt_tail(output: str, limit: int = 3000) -> str:
    """Baseline: the last `limit` characters of the test output."""
    return output if len(output) <= limit else "...\n" + output[-limit:]


_LOC = re.compile(r"^([\w./\\-]+\.(py|java)):(\d+):")


def excerpt_structured(output: str, limit: int = 1500) -> str:
    """Failing assertions + the traceback frames in repository files, instead of the full log.

    Understands pytest's default output and Maven/JUnit summaries; falls back to the tail.
    """
    lines = output.splitlines()
    keep: list[str] = []
    in_tb = False
    for i, line in enumerate(lines):
        s = line.rstrip()
        if re.match(r"^_{3,} .* _{3,}$", s):           # pytest test header: ____ test_x ____
            keep.append(s.strip("_ ").join(["### ", ""]))
            in_tb = True
            continue
        if s.startswith(("FAILED ", "ERROR ")) or re.match(r"^=+ .*(failed|error|passed).* =+$", s):
            keep.append(s)
            continue
        if in_tb and (s.startswith("E ") or s.startswith(">") or _LOC.match(s)):
            keep.append(s)
            continue
        if re.search(r"(Tests run:.*Failures|expected:<.*> but was:<|AssertionError|Exception:)", s):
            keep.append(s.strip())
            continue
        if "Error" in s and s.lstrip().startswith(("ModuleNotFoundError", "ImportError", "SyntaxError", "NameError")):
            keep.append(s.strip())
    # de-duplicate while preserving order
    seen, uniq = set(), []
    for k in keep:
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    text = "\n".join(uniq)
    if not text.strip():
        return excerpt_tail(output, limit)
    return text if len(text) <= limit else text[:limit] + "\n... [excerpt truncated]"
