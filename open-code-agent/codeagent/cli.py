import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

from .trial import trial
from .receipt import receipt
from .agent import engage, terminal
from .models import Endpoint, Script, validate
from .workspace import Workspace, atomic, prepare, workspace_lock


def doctor(model):
    ids = [item["id"] for item in model.request("/models")["data"]]
    print("Connected. Advertised models:", ids)
    if model.model not in ids:
        raise ValueError("Configured model identity missing")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        subprocess.run(["git", "init", "-q", tmp], check=True)
        (root / "probe.py").write_text("value = 1\n")
        ws = Workspace(root)
        for attempt in range(3):
            a, _ = model.step("Use the read tool to read line 1 of probe.py.", [])
            validate(a)
            if a != {"name": "read", "args": {"path":"probe.py","start":1,"end":1}}:
                raise ValueError("Model connected, read tool probe failed")
            print("Structured read passed", attempt+1)
            ws.path("probe.py").write_bytes(b"value = 1\n")
            history = [{"action":a,"observation":ws.data("probe.py").decode()}]
            a, _ = model.step("Propose changing the assignment in probe.py to value = 2. Use an empty test target.", history)
            validate(a)
            if a["name"] != "propose":
                raise ValueError("Structured read passed, edit probe failed")
            p, = prepare(ws, a["args"]["edits"], ws.snapshot())
            atomic(ws.path(p["path"]), p["after"].encode())
            if ws.data("probe.py") != b"value = 2\n":
                raise ValueError("Edit produced incorrect bytes")
            print("Disposable edit passed", attempt+1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["run","ask","resume","doctor","receipt","trial"])
    parser.add_argument("request", nargs="?")
    parser.add_argument("--profile", choices=["local","remote","fixture"], default="local")
    parser.add_argument("--acceptance", type=Path, help="External unittest suite required for success")
    parser.add_argument("--output", type=Path, help="New external patch file for a trial")
    args = parser.parse_args()
    try:
        if args.command == "receipt":
            if not args.request:
                raise ValueError("Supply the saved session path")
            summary = receipt(json.loads(Path(args.request).read_text()))
            print(json.dumps(summary, indent=2))
            return 0
        model = Script() if args.profile == "fixture" else Endpoint(args.profile)
        if args.command == "doctor":
            if args.profile == "fixture":
                raise ValueError("Doctor requires a live endpoint profile")
            doctor(model)
            return 0
        if not args.request:
            raise ValueError("Supply a task or a session file")
        parent = Path.home()/".codeagent"/"sessions"
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        file = Path(args.request).resolve() if args.command == "resume" else parent/(uuid.uuid4().hex+".json")
        if file.parent != parent.resolve():
            raise ValueError("Use a session from the codeagent sessions directory")
        print("Session:", file)
        with workspace_lock(parent, Path.cwd()):
            def approve(question):
                return input(question+" [y/N] ").strip().lower() in {"y","yes"}
            if args.command == "trial":
                if not args.acceptance or not args.output:
                    raise ValueError("trial requires --acceptance and --output")
                state = trial(Path.cwd(), file, args.request, model, approve, args.acceptance, args.output)
            else:
                state = engage(Path.cwd(), file, args.request, model, approve,
                               resume=args.command=="resume", navigation=args.command=="ask", acceptance=args.acceptance)
        return 0 if state["passed"] or "answer" in state else 1
    except (KeyboardInterrupt, EOFError):
        return 130
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        terminal(f"codeagent: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
