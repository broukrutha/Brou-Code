import json
import re
import time
from pathlib import Path
from fnmatch import fnmatchcase

from .models import validate
from .runner import run_tests
from .workspace import Workspace, digest, git, prepare, preview, reconcile, save


class TestBudget(Exception):
    pass


def terminal(value):
    print("".join(c if c in "\n\t" or c.isprintable() else repr(c)[1:-1] for c in str(value)))


def engage(root, file, task, model, approve, *, resume=False, compact=True, show=terminal, navigation=False, acceptance=None, failure_frame=None):
    ws = Workspace(root)
    start = time.perf_counter()
    if resume:
        s = json.loads(file.read_text())
        if (str(ws.root), model.model, getattr(model, "profile", "fixture")) != (s["root"], s["model"], s["profile"]):
            raise ValueError("Resume requires the original workspace, profile and model")
        if git(ws.root, "rev-parse", "HEAD").strip() != s["base"]:
            raise ValueError("Git revision changed since checkpoint")
    else:
        status = git(ws.root, "status", "--porcelain=v1", "--untracked-files=normal")
        s = dict(root=str(ws.root), task=task, model=model.model, profile=getattr(model,"profile","fixture"),
                 base=git(ws.root, "rev-parse", "HEAD").strip(), branch=git(ws.root,"rev-parse","--abbrev-ref","HEAD").strip(), phase="inspection", snapshot=ws.snapshot(), seen={}, pending=[], applied=[], calls=0,
                 history=[{"git_status": status[:2000], "files": ws.names[:80]}], trace=[],
                 tests=[], requests=0, navigation=navigation, compact=compact, elapsed=0)
        if failure_frame:
            s["history"][0]["failure_frame"] = failure_frame
            s["seen"][failure_frame["path"]] = digest(ws.data(failure_frame["path"]))
        show("Git status: " + (status or "clean"))
    if s["navigation"]:
        s["history"][0]["read_only"] = True
    configured = s.get("acceptance")
    if resume and acceptance and (not configured or str(Path(acceptance).resolve()) != configured["path"]):
        raise ValueError("Resume requires the original acceptance suite")
    acceptance_path = Path(configured["path"]) if configured else Path(acceptance).resolve() if acceptance else None
    suite = None
    if acceptance_path:
        if acceptance_path.is_relative_to(ws.root) or acceptance_path.suffix != ".py" or acceptance_path.stat().st_size > 96000:
            raise ValueError("Choose an external Python acceptance suite under 96 KB")
        suite = acceptance_path.read_bytes()
        suite_id = {"path": str(acceptance_path), "sha256": digest(suite)}
        if configured and configured != suite_id:
            raise ValueError("Acceptance suite changed since checkpoint")
        s["acceptance"] = suite_id
    def current():
        fresh = Workspace(root)
        if git(root, "rev-parse", "HEAD").strip() != s["base"]:
            raise ValueError("Git revision changed since checkpoint")
        if s.get("branch") and git(root,"rev-parse","--abbrev-ref","HEAD").strip() != s["branch"]:
            raise ValueError("Git branch changed since checkpoint")
        return fresh
    if resume:
        reconcile(current(), s)
        if s["phase"] == "completion":
            return s
    def event(kind, **kw):
        s["trace"].append(dict(event=kind, **kw))
        save(file, s)
    def stop(reason, passed=False):
        s.update(phase="completion", reason=reason, passed=passed)
        s["elapsed"] += round(time.perf_counter()-start, 4)
        event("completion", reason=reason)
        net = {}
        for patch in s["applied"]:
            combined = net.setdefault(patch["path"], dict(patch))
            combined["after"] = patch["after"]
        for patch in net.values():
            show(preview(patch))
        for test in s["tests"]:
            show(f'{test["command"]} -> {test["exit"]}')
        show(reason)
        return s
    def verify(target, *, external=False):
        if len(s["tests"]) >= 6:
            raise TestBudget
        reconcile(current(), s)
        if target and target not in {Path(n).name for n in ws.names}:
            raise ValueError("Unknown test target")
        result = run_tests(ws, acceptance=suite) if external else run_tests(ws, target or None)
        reconcile(current(), s)
        result["scope"] = "operator" if external else "repository"
        s["tests"].append(result)
        excerpt = result["output"][-5000:]
        show(excerpt)
        feedback = {"exit": result["exit"], "log": excerpt}
        if external:
            feedback["log"] = "Operator checks passed" if result["exit"] == 0 else "Operator checks failed"
            feedback["failed_checks"] = re.findall(r"^(?:FAIL|ERROR): (test_\w+)", excerpt, flags=re.MULTILINE)[:8]
        s["history"][-1]["observation"] = feedback
        event("test", target=target, exit=result["exit"], seconds=result["seconds"])
        return result["exit"] == 0
    def verified(target):
        if not verify(target):
            return False
        if target and target != "TestMain.java" and not verify(""):
            return False
        return suite is None or verify("", external=True)

    try:
        while True:
            if s["phase"] in {"proposed edit", "approval"}:
                s["phase"] = "approval"
                for p in s["pending"]:
                    show(preview(p))
                show("Test target: " + (s["target"] or "full unittest discovery"))
                event("approval_requested")
                if not approve("Apply this diff and run the indicated unittest suite?"):
                    return stop("Cancelled by user")
                s["phase"] = "execution"
                event("approved")
            if s["phase"] == "execution":
                reconcile(current(), s)
                s["applied"].extend(s["pending"])
                s["pending"] = []
                s["phase"] = "verification"
                event("written")
            if s["phase"] == "verification":
                reconcile(Workspace(root), s)
                target = s["target"]
                candidates = [n for n in ws.names if fnmatchcase(Path(n).name, "test*.py")]
                if s["compact"] and candidates == [target]:
                    target = ""  # The full discovery run already covers the sole test file.
                passed = verified(target)
                if passed:
                    return stop("Verified by test runner", True)
                if len(s["tests"]) >= 6:
                    return stop("Test budget exhausted")
                s["phase"] = "inspection"
                save(file, s)
            if s["calls"] >= 16 or s["requests"] >= 4:
                return stop("Model or repair budget exhausted")
            s["calls"] += 1
            event("request", call=s["calls"])
            t = time.perf_counter()
            try:
                a, usage = model.step(s["task"], s["history"])
            except OSError as exc:
                event("provider_error", error=type(exc).__name__, seconds=round(time.perf_counter()-t, 5))
                raise
            entry = {"action": a}
            s["history"].append(entry)
            event("model", action=a, usage=usage, seconds=round(time.perf_counter()-t, 5))
            try:
                validate(a)
                name, args = a["name"], a["args"]
                if name == "files":
                    obs = ws.names[:150]
                elif name == "search":
                    obs = ws.search(args["query"])
                elif name == "read":
                    n, lo, hi = args["path"], args["start"], args["end"]
                    if not 1 <= lo <= hi <= lo+100:
                        raise ValueError("Expected a 1-based range of up to 101 lines")
                    data = ws.data(n)
                    s["seen"][n] = digest(data)
                    obs = "\n".join(data.decode().splitlines()[lo-1:hi])[:6000]
                elif name == "diff":
                    obs = "".join(preview(p) for p in s["applied"])[-6000:]
                elif name == "answer":
                    if not s["navigation"]:
                        raise ValueError("Edit tasks require verified tests")
                    s["answer"] = args["text"]
                    return stop("Answer: " + s["answer"])
                elif name == "propose":
                    if s["navigation"]:
                        raise ValueError("Read-only task")
                    reconcile(ws, s)
                    s["pending"] = prepare(ws, args["edits"], s["seen"])
                    s["target"] = args["test"]
                    if s["target"] and (s["target"] not in ws.names or "/" in s["target"] or (s["target"] != "TestMain.java" and not (s["target"].startswith("test_") and s["target"].endswith(".py")))):
                        raise ValueError("Unknown test target")
                    s["phase"] = "proposed edit"
                    s["requests"] += 1
                    event("proposal", diff="".join(preview(p) for p in s["pending"]), target=s["target"])
                    continue
                else:
                    if len(s["tests"]) >= 6:
                        return stop("Test budget exhausted")
                    if not approve("Run " + (args["test"] or "full unittest discovery") + " in the isolated workspace?"):
                        return stop("Cancelled by user")
                    passed = verified(args["test"]) if s["applied"] else verify(args["test"])
                    if passed and s["applied"]:
                        return stop("Verified by test runner", True)
                    obs = entry["observation"]
            except (ValueError, KeyError, TypeError) as exc:
                obs = {"error": str(exc)}
            entry["observation"] = obs
            event("result", observation=obs)
            if sum(x == entry for x in s["history"]) >= 3:
                return stop("Repeated ineffective action")
    except TestBudget:
        return stop("Test budget exhausted")
    except (EOFError, KeyboardInterrupt):
        save(file, s)
        show("Interrupted. Resume with this session file.")
        raise
