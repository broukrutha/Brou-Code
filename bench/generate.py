"""Generate a large, verifiable bug-fix benchmark from the fixture apps (mutation-based, SWE-style).

For every function in every fixture package we inject one realistic bug at a time, run the app's full
test suite against it, and keep only bugs the tests catch ("killed mutants"). Each kept bug becomes a task:

  * the repository the agent sees has the bug, and the tests that catch it are REMOVED (so the visible
    suite passes, like a real regression nobody has a test for yet);
  * the prompt is a plain-language bug report made from the hidden tests' docstrings (no file names);
  * acceptance = the fixture's ORIGINAL full test suite, run from outside the repo against the agent's code.

Hard tier: pairs of bugs in different modules of the large apps, reported together.

    python bench/generate.py            # writes bench/generated/tasks.jsonl and summary.json
"""
from __future__ import annotations

import ast
import copy
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = {"shop": "small", "textkit": "small", "todo": "small", "photogram": "large", "tunebox": "large",
            "marketlane": "large"}
OUT = ROOT / "bench" / "generated"
CAP_PER_FUNCTION = 12
HARD_PAIRS = 320
SEED = 20261118

CMP_SWAP = {ast.Lt: (ast.LtE, ast.Gt), ast.LtE: (ast.Lt, ast.GtE), ast.Gt: (ast.GtE, ast.Lt), ast.GtE: (ast.Gt, ast.LtE),
            ast.Eq: (ast.NotEq,), ast.NotEq: (ast.Eq,), ast.In: (ast.NotIn,), ast.NotIn: (ast.In,),
            ast.Is: (ast.IsNot,), ast.IsNot: (ast.Is,)}
BIN_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add}
NORMALIZERS = {"lower", "strip", "lstrip", "rstrip"}


# ------------------------------------------------------------------ source spans
class Source:
    def __init__(self, text: str):
        self.text = text
        self.lines = text.splitlines(keepends=True)
        self.starts, pos = [], 0
        for line in self.lines:
            self.starts.append(pos)
            pos += len(line)

    def offset(self, lineno: int, col_bytes: int) -> int:
        line = self.lines[lineno - 1]
        return self.starts[lineno - 1] + len(line.encode("utf-8")[:col_bytes].decode("utf-8", "ignore"))

    def span(self, node) -> tuple[int, int]:
        return self.offset(node.lineno, node.col_offset), self.offset(node.end_lineno, node.end_col_offset)


def enclosing_functions(tree):
    """Map each node id to the name of the function (or Class.method) that contains it."""
    owner = {}

    def visit(node, name):
        for child in ast.iter_child_nodes(node):
            child_name = name
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                child_name = f"{name}.{child.name}" if name and "." not in name and name[0].isupper() else child.name
            elif isinstance(child, ast.ClassDef):
                child_name = child.name
            owner[id(child)] = child_name
            visit(child, child_name)
    visit(tree, None)
    return owner


def candidates(path: Path):
    """Yield (function, operator, line, start, end, replacement) for every single-site mutation in a file."""
    text = path.read_text(encoding="utf-8")
    src, tree = Source(text), ast.parse(text)
    owner = enclosing_functions(tree)
    in_fstring = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            for sub in ast.walk(node):
                in_fstring.add(id(sub))
    docstrings = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and node.body and isinstance(node.body[0], ast.Expr):
            docstrings.add(id(node.body[0].value))

    def emit(node, op, replacement):
        fn = owner.get(id(node))
        if fn is None or id(node) in in_fstring:
            return None
        start, end = src.span(node)
        return {"function": fn, "op": op, "line": node.lineno, "start": start, "end": end,
                "original": text[start:end], "replacement": replacement}

    for node in ast.walk(tree):
        out = []
        if isinstance(node, ast.Compare):
            for i, op in enumerate(node.ops):
                for alt in CMP_SWAP.get(type(op), ()):
                    m = copy.deepcopy(node)
                    m.ops[i] = alt()
                    out.append(emit(node, f"compare:{type(op).__name__}->{alt.__name__}", ast.unparse(m)))
        elif isinstance(node, ast.BoolOp):
            m = copy.deepcopy(node)
            m.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            out.append(emit(node, "boolop:swap", ast.unparse(m)))
        elif isinstance(node, ast.BinOp) and type(node.op) in BIN_SWAP:
            m = copy.deepcopy(node)
            m.op = BIN_SWAP[type(node.op)]()
            out.append(emit(node, f"arith:{type(node.op).__name__}", ast.unparse(m)))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            out.append(emit(node, "not:drop", ast.unparse(node.operand)))
        elif isinstance(node, ast.Constant) and id(node) not in docstrings:
            if isinstance(node.value, bool):
                out.append(emit(node, "bool:flip", repr(not node.value)))
            elif isinstance(node.value, int):
                out.append(emit(node, "const:+1", repr(node.value + 1)))
                if node.value > 0:
                    out.append(emit(node, "const:-1", repr(node.value - 1)))
        elif isinstance(node, ast.Raise):
            out.append(emit(node, "raise:drop", "pass"))
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("min", "max"):
            m = copy.deepcopy(node)
            m.func.id = "max" if node.func.id == "min" else "min"
            out.append(emit(node, "call:min<->max", ast.unparse(m)))
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in NORMALIZERS
              and not node.args and not node.keywords):
            out.append(emit(node, f"call:drop-{node.func.attr}", ast.unparse(node.func.value)))
        # a forgotten step: drop a call statement, an augmented assignment, or an attribute assignment
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and id(node.value) not in docstrings:
            out.append(emit(node, "stmt:drop-call", "pass"))
        elif isinstance(node, ast.AugAssign) or (isinstance(node, ast.Assign) and len(node.targets) == 1
                                                 and isinstance(node.targets[0], (ast.Attribute, ast.Subscript))):
            out.append(emit(node, "stmt:drop-assign", "pass"))
        # inverted condition
        if isinstance(node, (ast.If, ast.While)) and not isinstance(node.test, ast.UnaryOp):
            out.append(emit(node.test, "if:negate", f"not ({ast.unparse(node.test)})"))
        # swapped positional arguments (both simple names)
        if isinstance(node, ast.Call) and len(node.args) >= 2:
            for i in range(len(node.args) - 1):
                x, y = node.args[i], node.args[i + 1]
                if isinstance(x, ast.Name) and isinstance(y, ast.Name) and x.id != y.id:
                    m = copy.deepcopy(node)
                    m.args[i], m.args[i + 1] = m.args[i + 1], m.args[i]
                    out.append(emit(node, "call:swap-args", ast.unparse(m)))
        for c in out:
            if c and c["replacement"] != c["original"]:
                yield c


def apply_edits(text: str, edits: list[dict]) -> str:
    for e in sorted(edits, key=lambda e: e["start"], reverse=True):
        text = text[:e["start"]] + e["replacement"] + text[e["end"]:]
    return text


# ------------------------------------------------------------------ running tests
FAILED = re.compile(r"^FAILED (\S+?)::(\w+)", re.M)


def run_suite(repo: Path, timeout: int = 30) -> tuple[str, set[tuple[str, str]]]:
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider"],
                           cwd=repo, capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    except subprocess.TimeoutExpired:
        return "timeout", set()
    if r.returncode == 0:
        return "pass", set()
    failed = {(f, name) for f, name in FAILED.findall(r.stdout)}
    return ("fail" if failed else "error"), failed


def test_docs(fixture_dir: Path) -> dict[tuple[str, str], str]:
    docs = {}
    for tf in sorted((fixture_dir / "tests").glob("test_*.py")):
        tree = ast.parse(tf.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                doc = ast.get_docstring(node) or node.name.removeprefix("test_").replace("_", " ").capitalize() + "."
                docs[(f"tests/{tf.name}", node.name)] = " ".join(doc.split())
    return docs


def report(failing, docs) -> str:
    lines, seen = [], set()
    for key in sorted(failing):
        d = docs.get(key)
        if d and d not in seen:
            seen.add(d)
            lines.append(d)
    return " ".join(f"({i + 1}) {d}" for i, d in enumerate(lines[:3])) if len(lines) > 1 else (lines[0] if lines else "")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    all_mutants = []
    for fixture, tier in FIXTURES.items():
        fdir = ROOT / "fixtures" / fixture
        pkg = fdir / fixture
        cands = []
        for py in sorted(pkg.glob("*.py")):
            if py.name == "__init__.py":
                continue
            for c in candidates(py):
                c.update(fixture=fixture, tier=tier, file=f"{fixture}/{py.name}")
                cands.append(c)
        print(f"{fixture}: {len(cands)} candidate bugs", flush=True)
        workers = min(8, os.cpu_count() or 2)
        pool_dirs = []
        for _ in range(workers):
            d = Path(tempfile.mkdtemp(prefix=f"gen-{fixture}-")) / fixture
            shutil.copytree(fdir, d, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
            pool_dirs.append(d)
        assert run_suite(pool_dirs[0])[0] == "pass", f"{fixture} suite must pass before mutation"
        free = list(pool_dirs)
        lock = threading.Lock()

        def judge(c):
            with lock:
                d = free.pop()
            try:
                target = d / c["file"]
                original = target.read_text(encoding="utf-8")
                mutated = apply_edits(original, [c])
                try:
                    compile(mutated, c["file"], "exec")
                except SyntaxError:
                    return None
                target.write_text(mutated, encoding="utf-8")
                verdict, failing = run_suite(d)
                target.write_text(original, encoding="utf-8")
                if verdict != "fail":
                    return None  # survived (tests miss it), crashed collection, or hung: not a fair task
                c["failing"] = sorted(failing)
                return c
            finally:
                with lock:
                    free.append(d)
        with ThreadPoolExecutor(workers) as ex:
            killed = [c for c in ex.map(judge, cands) if c]
        for d in pool_dirs:
            shutil.rmtree(d.parent, ignore_errors=True)
        by_fn = defaultdict(list)
        for c in killed:
            by_fn[(c["file"], c["function"])].append(c)
        kept = []
        for key in sorted(by_fn):
            group = by_fn[key]
            rng.shuffle(group)
            kept += group[:CAP_PER_FUNCTION]
        print(f"{fixture}: {len(killed)} caught by tests, {len(kept)} kept (max {CAP_PER_FUNCTION} per function)", flush=True)
        docs = test_docs(fdir)
        for c in kept:
            c["report"] = report(c["failing"], docs)
        all_mutants += [c for c in kept if c["report"]]

    tasks = []
    for i, c in enumerate(all_mutants):
        tasks.append({"id": f"g{i + 1:04d}-{c['fixture']}-{c['function'].replace('.', '_')}", "repo": c["fixture"],
                      "tier": c["tier"], "category": c["op"].split(":")[0], "split": "generated",
                      "prompt": f"Bug report: {c['report']} That is not what happens now. Find the cause, fix it, "
                                f"add a regression test, and run the tests.",
                      "edits": [{k: c[k] for k in ("file", "start", "end", "original", "replacement")}],
                      "hide": [list(f) for f in c["failing"]], "bugs": [{k: c[k] for k in ("file", "function", "op", "line")}]})
    # hard tier: two bugs in different modules of a large app, verified together
    large = [c for c in all_mutants if c["tier"] == "large"]
    pairs, attempts = [], 0
    check_dirs = {}
    while len(pairs) < HARD_PAIRS and attempts < HARD_PAIRS * 20:
        attempts += 1
        a, b = rng.sample(large, 2)
        if a["fixture"] != b["fixture"] or a["file"] == b["file"] or set(map(tuple, a["failing"])) & set(map(tuple, b["failing"])):
            continue
        key = tuple(sorted((id(a), id(b))))
        if key in {tuple(sorted((id(x), id(y)))) for x, y in pairs}:
            continue
        pairs.append((a, b))
    # verify each pair together: the combined bug must still be caught by the suite
    def pair_ok(pair):
        a, b = pair
        d = Path(tempfile.mkdtemp(prefix="gen-pair-")) / a["fixture"]
        shutil.copytree(ROOT / "fixtures" / a["fixture"], d, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        try:
            for c in (a, b):
                f = d / c["file"]
                f.write_text(apply_edits(f.read_text(encoding="utf-8"), [c]), encoding="utf-8")
            return run_suite(d)[0] == "fail"
        finally:
            shutil.rmtree(d.parent, ignore_errors=True)
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as ex:
        pairs = [p for p, ok in zip(pairs, ex.map(pair_ok, pairs)) if ok]
    print(f"hard tier: {len(pairs)} verified two-bug tasks", flush=True)
    for j, (a, b) in enumerate(pairs):
        tasks.append({"id": f"h{j + 1:04d}-{a['fixture']}-2bugs", "repo": a["fixture"], "tier": "hard", "category": "two-bugs",
                      "split": "generated",
                      "prompt": f"Two bug reports from users: (A) {a['report']} (B) {b['report']} Neither is what happens now. "
                                f"Find and fix both causes, add regression tests, and run the tests.",
                      "edits": [{k: c[k] for k in ("file", "start", "end", "original", "replacement")} for c in (a, b)],
                      "hide": sorted({tuple(f) for f in a["failing"]} | {tuple(f) for f in b["failing"]}),
                      "bugs": [{k: c[k] for k in ("file", "function", "op", "line")} for c in (a, b)]})
    with open(OUT / "tasks.jsonl", "w", encoding="utf-8") as fh:
        for t in tasks:
            fh.write(json.dumps(t) + "\n")
    summary = {"total": len(tasks), "by_tier": Counter(t["tier"] for t in tasks), "by_repo": Counter(t["repo"] for t in tasks),
               "by_category": Counter(t["category"] for t in tasks), "seed": SEED, "cap_per_function": CAP_PER_FUNCTION}
    (OUT / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
