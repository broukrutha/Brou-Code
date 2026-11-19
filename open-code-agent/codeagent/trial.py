"""Review candidate changes without writing to the developer's working tree."""
import ast
import os
import re
from pathlib import Path
import subprocess
import tempfile

from .agent import engage, terminal
from .runner import run_tests
from .workspace import Workspace, digest, git, save


def failing_frame(ws, log):
    # Only expose repository frames. External test code and its traceback stay local.
    matches = re.findall(r'File "/work/([^"]+\.py)", line (\d+)', log)
    for name, number in reversed(matches):
        if name not in ws.names or Path(name).name.startswith("test"):
            continue
        source = ws.data(name).decode(errors="replace")
        line = int(number)
        try:
            funcs = [n for n in ast.walk(ast.parse(source)) if isinstance(n,(ast.FunctionDef, ast.AsyncFunctionDef))
                     and n.lineno <= line <= n.end_lineno]
        except SyntaxError:
            funcs = []
        start, end = max(1,line-12), line+12
        if funcs:
            f = min(funcs,key=lambda n:n.end_lineno-n.lineno)
            if f.end_lineno-f.lineno <= 70:
                start, end = f.lineno, f.end_lineno
        return dict(path=name, failing_line=line, start=start, end=end,
                    source="\n".join(source.splitlines()[start-1:end])[:4400])
    return None


def trial(root, journal, task, model, approve, suite, output, show=terminal):
    source = Workspace(root)
    suite, output = Path(suite).resolve(), Path(output).resolve()
    if output.is_relative_to(source.root) or suite.is_relative_to(source.root):
        raise ValueError("Keep the acceptance suite and exported patch outside the repository")
    if suite.suffix != ".py" or suite.stat().st_size > 96000:
        raise ValueError("Choose a Python acceptance suite under 96 KB")
    suite_hash = digest(suite.read_bytes())
    if output.exists():
        raise ValueError("Choose a new patch filename")
    before = source.snapshot()
    revision = git(source.root, "rev-parse", "HEAD").strip()
    branch = git(source.root, "rev-parse", "--abbrev-ref", "HEAD").strip()
    with tempfile.TemporaryDirectory() as temp:
        staging = Path(temp)
        for name in source.names:
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.data(name))
        for args in (["init","-q"], ["-c","core.autocrlf=false","add","-f","."],
                     ["-c","user.name=CodeAgent","-c","user.email=trial@example.invalid","commit","-qm","Source snapshot"]):
            subprocess.run(["git","-C",str(staging),*args],check=True,capture_output=True)
        trial_workspace = Workspace(staging)
        if trial_workspace.snapshot() != before:
            raise ValueError("Source changed during trial setup")
        baseline = run_tests(trial_workspace,acceptance=suite.read_bytes())
        frame = failing_frame(trial_workspace,baseline["output"]) if baseline["exit"] else None
        state = engage(staging,journal,task,model,approve,acceptance=suite,show=show,failure_frame=frame)
        state["baseline_acceptance_exit"] = baseline["exit"]
        state["trial_source"] = {"base":revision,"branch":branch}
        state["patch_exported"] = False
        save(journal,state)
        if state.get("passed"):
            if (digest(suite.read_bytes()) != suite_hash or state["acceptance"]["sha256"] != suite_hash or
                    Workspace(source.root).snapshot() != before or
                    git(source.root,"rev-parse","HEAD").strip() != revision or
                    git(source.root,"rev-parse","--abbrev-ref","HEAD").strip() != branch):
                state.update(passed=False, reason="Source changed during trial or acceptance suite drifted. No patch exported.")
                save(journal,state)
                raise ValueError(state["reason"])
            patch = subprocess.check_output(["git","-C",str(staging),"-c","core.autocrlf=false",
                    "diff","--binary","--no-ext-diff","--no-textconv","HEAD","--"])
            if not patch:
                raise ValueError("Trial produced no change")
            subprocess.run(["git","-C",str(source.root),"apply","--check","-"],input=patch,
                           check=True,capture_output=True)
            with output.open("xb") as handle:
                try:
                    handle.write(patch)
                    handle.flush()
                    os.fsync(handle.fileno())
                except BaseException:
                    handle.close()
                    output.unlink(missing_ok=True)
                    raise
            state.update(patch_exported=True, patch_sha256=digest(patch))
            save(journal,state)
            show(f"Verified patch: {output}")
        return state
