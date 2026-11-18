"""Benchmark harness.

Every run starts from a fresh copy of the same fixture revision (git-initialised), uses the
same budgets and runner, and is judged by hidden acceptance tests that live outside the
repository the agent edits (bench/tasks/<id>/accept_test.py). A run *passes* only if the
acceptance tests AND the repository's own test suite pass on the final tree.
"""
from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import asdict
from pathlib import Path

from .agent import Agent, Budgets, Options
from .cli import PROJECT_ROOT, git_init
from .config import load_config, resolve_profile
from .providers import ProviderError, ScriptedProvider, provider_from_profile
from .runner import Runner
from .session import Session
from .workspace import Workspace

TASKS_DIR = PROJECT_ROOT / "bench" / "tasks"
FIXTURES = PROJECT_ROOT / "fixtures"
TEST_CMD = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "{target}"]

# One switch per variant, so each change is evaluated individually against the baseline.
VARIANTS: dict[str, dict] = {
    "baseline": {},
    "dedup": {"dedup_reads": True},
    "excerpt": {"failure_excerpt": "structured"},
    "impact": {"impact_hints": True},
    "blocks": {"edit_format": "blocks"},
    "blocks+complete": {"edit_format": "blocks", "impact_hints": True, "check_requested_tests": True},
    "lenient": {},                     # same controller; decoding without the JSON grammar (see VARIANT_PROFILE)
}
# Inference-request overrides a variant needs (the JSON grammar would forbid text after the JSON header).
VARIANT_PROFILE = {"blocks": {"json_response_format": False}, "lenient": {"json_response_format": False},
                   "blocks+complete": {"json_response_format": False}}
BENCH_BUDGETS = dict(max_model_calls=20, max_wall_s=300, max_repairs=3)


def load_tasks(split: str = "all", ids: str | None = None) -> list[dict]:
    tasks = []
    for d in sorted(TASKS_DIR.iterdir()):
        if not (d / "task.json").exists():
            continue
        t = json.loads((d / "task.json").read_text())
        t["dir"] = str(d)
        if split != "all" and t["split"] != split:
            continue
        if ids and t["id"] not in ids.split(","):
            continue
        tasks.append(t)
    return tasks


def prepare_repo(task: dict, base: Path) -> Path:
    repo = base / "repo"
    shutil.copytree(FIXTURES / task["repo"], repo, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    git_init(repo)
    return repo


def acceptance(task: dict, repo: Path) -> dict:
    """Run hidden acceptance tests from a directory the agent never saw, plus the repo's own suite."""
    with tempfile.TemporaryDirectory(prefix="accept-") as adir:
        shutil.copy(Path(task["dir"]) / "accept_test.py", Path(adir) / f"test_accept_{task['id'].replace('-', '_')}.py")
        env = {**os.environ, "CODEAGENT_REPO": str(repo), "PYTHONDONTWRITEBYTECODE": "1"}
        a = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", adir],
                           cwd=adir, env=env, capture_output=True, text=True, timeout=300)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, text=True, timeout=300)
    return {"accept_exit": a.returncode, "repo_suite_exit": r.returncode,
            "accept_tail": a.stdout[-600:], "passed": a.returncode == 0 and r.returncode == 0}


class MemSampler:
    """Peak RSS of the local inference server process during one run (Linux /proc; Windows: n/a)."""

    def __init__(self, pid: int | None):
        self.pid, self.peak_kb, self._stop = pid, 0, threading.Event()

    def _rss(self) -> int:
        try:
            for line in open(f"/proc/{self.pid}/status"):
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
        except OSError:
            pass
        return 0

    def __enter__(self):
        if self.pid:
            def loop():
                while not self._stop.is_set():
                    self.peak_kb = max(self.peak_kb, self._rss())
                    self._stop.wait(0.5)
            self._t = threading.Thread(target=loop, daemon=True)
            self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()


def oracle_provider(task: dict) -> ScriptedProvider:
    """Deterministic 'perfect model' replaying bench/tasks/<id>/solution.json. Integration-test only."""
    sol = json.loads((Path(task["dir"]) / "solution.json").read_text())
    script = []
    for step in sol:
        if not step.get("create"):
            script.append({"tool": "read_file", "args": {"path": step["path"]}})
        script.append({"tool": "propose_patch", "args": step})
    script += [{"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "oracle"}}]
    return ScriptedProvider(script, name="oracle")


def run_one(task: dict, variant: str, profile: dict | None, allow_remote: bool, server_pid: int | None,
            out_dir: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"bench-{task['id']}-") as tmp:
        base = Path(tmp)
        repo = prepare_repo(task, base)
        ws = Workspace(repo)
        provider = (oracle_provider(task) if profile is None
                    else provider_from_profile({**profile, **VARIANT_PROFILE.get(variant, {})}, allow_remote))
        runner = Runner(ws, TEST_CMD, mode="local", timeout_s=60)
        session = Session.create(str(repo), task["prompt"], base_dir=out_dir / "sessions")
        agent = Agent(ws, provider, runner, session, approver=lambda p: "yes", budgets=Budgets(**BENCH_BUDGETS),
                      options=Options(**VARIANTS[variant]), ui=lambda m: None)
        t0 = time.monotonic()
        with MemSampler(server_pid) as mem:
            outcome = agent.run(task["prompt"])
        wall = time.monotonic() - t0
        acc = acceptance(task, repo)
    c = outcome.counters
    return {"task": task["id"], "split": task["split"], "category": task["category"], "variant": variant,
            "model": provider.model, "status": outcome.status, "stop_reason": outcome.stop_reason,
            "accepted": acc["passed"], "accept_exit": acc["accept_exit"], "repo_suite_exit": acc["repo_suite_exit"],
            "wall_s": round(wall, 2), "timeout": "wall-clock" in outcome.stop_reason,
            "model_calls": c["model_calls"], "prompt_tokens": c["prompt_tokens"], "completion_tokens": c["completion_tokens"],
            "tool_calls": c["tool_calls"], "format_errors": c["format_errors"], "repairs": c["repairs"],
            "repeated_reads": c["repeated_reads"], "patch_errors": c["patch_errors"], "test_runs": c["test_runs"],
            "test_time_s": round(c["test_time_s"], 2), "model_time_s": round(c["model_time_s"], 2),
            "peak_server_rss_mb": round(mem.peak_kb / 1024, 1) if server_pid else None,
            "session": session.id, "diff": outcome.diff, "accept_tail": acc["accept_tail"]}


def summarize(rows: list[dict]) -> str:
    lines = ["| variant | split | runs | accepted | % | median wall (accepted) | timeouts | tokens/accepted task | calls/run | repeated reads | format errs | test time |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    keyset = sorted({(r["variant"], r["split"]) for r in rows})
    for split in ("tune", "heldout", "all"):
        for variant in sorted({r["variant"] for r in rows}):
            rs = [r for r in rows if r["variant"] == variant and (split == "all" or r["split"] == split)]
            if not rs:
                continue
            acc = [r for r in rs if r["accepted"]]
            tok = sum(r["prompt_tokens"] + r["completion_tokens"] for r in rs)
            med = statistics.median(r["wall_s"] for r in acc) if acc else float("nan")
            lines.append(f"| {variant} | {split} | {len(rs)} | {len(acc)} | {100 * len(acc) / len(rs):.0f}% | {med:.1f}s | "
                         f"{sum(r['timeout'] for r in rs)} | {tok / len(acc) if acc else float('inf'):,.0f} | "
                         f"{statistics.mean(r['model_calls'] for r in rs):.1f} | {sum(r['repeated_reads'] for r in rs)} | "
                         f"{sum(r['format_errors'] for r in rs)} | {sum(r['test_time_s'] for r in rs):.1f}s |")
    return "\n".join(lines)


def cmd_bench(args) -> int:
    tasks = load_tasks(args.split, args.tasks)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    profile = None
    if args.profile != "oracle":
        cfg = load_config(None)
        profile = resolve_profile(cfg, args.profile)
    variants = args.variant.split(",")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    results_path = out / f"results-{stamp}.jsonl"
    rows = []
    for trial in range(args.trials):
        for task in tasks:
            for variant in variants:
                try:
                    row = run_one(task, variant, profile, args.allow_remote, args.server_pid, out)
                except ProviderError as exc:
                    print(f"provider error: {exc}")
                    return 2
                row["trial"] = trial
                rows.append(row)
                with open(results_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row) + "\n")
                print(f"[{trial}] {task['id']:<24} {variant:<9} {row['status']:<17} accepted={row['accepted']!s:<5} "
                      f"wall={row['wall_s']:>6.1f}s calls={row['model_calls']:>2} tok={row['prompt_tokens'] + row['completion_tokens']:>6}",
                      flush=True)
    table = summarize(rows)
    (out / f"summary-{stamp}.md").write_text(table + "\n")
    print("\n" + table)
    print(f"\nresults: {results_path}")
    return 0
