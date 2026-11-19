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
from .cli import FIXTURES_DIR, PROJECT_ROOT, git_init
from .config import load_config, resolve_profile
from .providers import ProviderError, ScriptedProvider, provider_from_profile
from .runner import Runner
from .session import Session
from .workspace import Workspace

TASKS_DIR = PROJECT_ROOT / "bench" / "tasks"
FIXTURES = FIXTURES_DIR
TEST_CMD = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "{target}"]

# One switch per variant, so each change is evaluated individually against the baseline.
VARIANTS: dict[str, dict] = {
    "baseline": {},
    "dedup": {"dedup_reads": True},
    "excerpt": {"failure_excerpt": "structured"},
    "impact": {"impact_hints": True},
    "blocks": {"edit_format": "blocks"},
    "blocks+complete": {"edit_format": "blocks", "impact_hints": True, "check_requested_tests": True},
    "blocks+prove": {"edit_format": "blocks", "prove_fix": True},
    "blocks+lines": {"edit_format": "blocks", "line_edits": True},
    "blocks-nomap": {"edit_format": "blocks", "repo_map": False},   # the repo map is on by default; this measures it
    "lenient": {},                     # same controller; decoding without the JSON grammar (see VARIANT_PROFILE)
}
# Inference-request overrides a variant needs (the JSON grammar would forbid text after the JSON header).
VARIANT_PROFILE = {"blocks": {"json_response_format": False}, "lenient": {"json_response_format": False},
                   "blocks+complete": {"json_response_format": False}, "blocks+prove": {"json_response_format": False},
                   "blocks+lines": {"json_response_format": False}, "blocks-nomap": {"json_response_format": False}}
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


GENERATED = PROJECT_ROOT / "bench" / "generated" / "tasks.jsonl"


def load_generated(tier: str | None = None, ids: str | None = None) -> list[dict]:
    """The mutation-generated suite (bench/generate.py). split = tier: small | large | hard."""
    if not GENERATED.exists():
        return []
    tasks = []
    for line in GENERATED.read_text(encoding="utf-8").splitlines():
        t = json.loads(line)
        t["split"], t["kind"] = t["tier"], "generated"
        if (tier and t["tier"] != tier) or (ids and t["id"] not in ids.split(",")):
            continue
        tasks.append(t)
    return tasks


def _drop_tests(text: str, names: set[str]) -> str:
    """Remove the named test functions (with their decorators) from a test module."""
    import ast
    lines = text.splitlines(keepends=True)
    cut = set()
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            cut.update(range(first, node.end_lineno + 1))
    return "".join(l for i, l in enumerate(lines, 1) if i not in cut)


def prepare_repo(task: dict, base: Path) -> Path:
    repo = base / "repo"
    shutil.copytree(FIXTURES / task["repo"], repo, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    if task.get("kind") == "generated":
        by_file: dict[str, list] = {}
        for e in task["edits"]:
            by_file.setdefault(e["file"], []).append(e)
        for rel, edits in by_file.items():
            f = repo / rel
            text = f.read_text(encoding="utf-8")
            for e in sorted(edits, key=lambda e: e["start"], reverse=True):
                assert text[e["start"]:e["end"]] == e["original"], f"fixture changed since generation: {rel}"
                text = text[:e["start"]] + e["replacement"] + text[e["end"]:]
            f.write_text(text, encoding="utf-8")
        hidden: dict[str, set] = {}
        for test_file, name in task["hide"]:
            hidden.setdefault(test_file, set()).add(name)
        for test_file, names in hidden.items():
            f = repo / test_file
            f.write_text(_drop_tests(f.read_text(encoding="utf-8"), names), encoding="utf-8")
    git_init(repo)
    return repo


def acceptance(task: dict, repo: Path) -> dict:
    """Run hidden acceptance tests from a directory the agent never saw, plus the repo's own suite.

    Generated tasks: the hidden tests are the fixture's ORIGINAL full suite, run against the agent's code.
    """
    with tempfile.TemporaryDirectory(prefix="accept-") as adir:
        env = {**os.environ, "BROUCODE_REPO": str(repo), "PYTHONDONTWRITEBYTECODE": "1"}
        if task.get("kind") == "generated":
            shutil.copytree(FIXTURES / task["repo"] / "tests", Path(adir) / "tests", ignore=shutil.ignore_patterns("__pycache__"))
            env["PYTHONPATH"] = str(repo)
        else:
            shutil.copy(Path(task["dir"]) / "accept_test.py", Path(adir) / f"test_accept_{task['id'].replace('-', '_')}.py")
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


def _oracle_fix(task: dict) -> list[dict]:
    """Patches that undo a generated task's bugs, written the way a model would (whole lines as SEARCH text)."""
    steps: dict[str, list] = {}
    for e in task["edits"]:
        original = (FIXTURES / task["repo"] / e["file"]).read_text(encoding="utf-8")
        mutated = original[:e["start"]] + e["replacement"] + original[e["end"]:]
        a = original.rfind("\n", 0, e["start"]) + 1
        b_orig = original.find("\n", e["end"])
        b_orig = len(original) if b_orig == -1 else b_orig
        b_mut = b_orig + len(e["replacement"]) - (e["end"] - e["start"])
        old, new = mutated[a:b_mut], original[a:b_orig]
        while mutated.count(old) > 1 and a > 0:  # widen until the SEARCH text is unique
            a = mutated.rfind("\n", 0, a - 1) + 1
            old, new = mutated[a:b_mut], original[a:b_orig]
        steps.setdefault(e["file"], []).append({"old": old, "new": new})
    return [{"path": f, "edits": eds} for f, eds in steps.items()]


def oracle_provider(task: dict) -> ScriptedProvider:
    """Deterministic 'perfect model': replays the reference solution through the real controller."""
    sol = _oracle_fix(task) if task.get("kind") == "generated" else json.loads((Path(task["dir"]) / "solution.json").read_text())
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
    order = ["tune", "heldout", "small", "large", "hard"]
    splits = sorted({r["split"] for r in rows}, key=lambda s: (order.index(s) if s in order else 99, s)) + ["all"]
    for split in splits:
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


def select_tasks(args) -> list[dict]:
    suite = getattr(args, "suite", "handwritten")
    tasks = []
    if suite in ("handwritten", "all"):
        tasks += load_tasks(args.split if args.split in ("tune", "heldout", "all") else "all", args.tasks)
    if suite in ("generated", "all"):
        tasks += load_generated(getattr(args, "tier", None), args.tasks)
    if getattr(args, "sample", None):
        import random
        rng = random.Random(args.seed)
        by_split: dict[str, list] = {}
        for t in tasks:
            by_split.setdefault(t["split"], []).append(t)
        per = max(1, args.sample // len(by_split))   # stratified: the same number from each split / tier
        tasks = [t for split in sorted(by_split) for t in rng.sample(by_split[split], min(per, len(by_split[split])))]
    return tasks


def cmd_bench(args) -> int:
    if not TASKS_DIR.is_dir():
        print("bench needs a source checkout (git clone the repository, then py -m pip install -e .)")
        return 2
    tasks = select_tasks(args)
    print(f"{len(tasks)} tasks", flush=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    profile = None
    if args.profile != "oracle":
        cfg = load_config(None)
        profile = resolve_profile(cfg, args.profile)
    variants = args.variant.split(",")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    results_path = out / f"results-{stamp}.jsonl"
    rows, lock = [], threading.Lock()
    jobs = [(trial, task, variant) for trial in range(args.trials) for task in tasks for variant in variants]

    def one(job):
        trial, task, variant = job
        row = run_one(task, variant, profile, args.allow_remote, args.server_pid, out)
        row["trial"] = trial
        with lock:
            rows.append(row)
            with open(results_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row) + "\n")
            if not args.quiet:
                print(f"[{trial}] {task['id'][:34]:<34} {variant:<9} {row['status']:<17} accepted={row['accepted']!s:<5} "
                      f"wall={row['wall_s']:>6.1f}s calls={row['model_calls']:>2} tok={row['prompt_tokens'] + row['completion_tokens']:>6}",
                      flush=True)
            elif len(rows) % 50 == 0:
                print(f"{len(rows)}/{len(jobs)} done, {sum(r['accepted'] for r in rows)} accepted", flush=True)
        return row
    try:
        if args.workers > 1:  # for GPU / hosted endpoints that serve requests in parallel
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(args.workers) as ex:
                list(ex.map(one, jobs))
        else:
            for job in jobs:
                one(job)
    except ProviderError as exc:
        print(f"provider error: {exc}")
        return 2
    table = summarize(rows)
    (out / f"summary-{stamp}.md").write_text(table + "\n")
    print("\n" + table)
    print(f"\nresults: {results_path}")
    return 0
