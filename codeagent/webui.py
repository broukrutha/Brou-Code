"""`codeagent ui`: a local web page to run a task, review each diff, and see verification.

Same controller as `codeagent run`; the browser is just another approver and log sink.
Security: binds 127.0.0.1 only; every request must carry a localhost Host header (blocks DNS
rebinding) and every POST a per-launch token embedded in the page (blocks cross-site requests).
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import tempfile
import threading
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from .cli import PROJECT_ROOT, build_agent, git_init
from .config import load_config, resolve_profile, resolve_runner_mode
from .providers import ProviderError, provider_from_profile
from .session import Session
from .workspace import PathError

PAGE = Path(__file__).with_name("ui.html")
EXAMPLES = {
    "shop": "Fix the discount calculation so a zero-percent discount preserves the original price. "
            "Add a regression test and run the relevant tests.",
    "textkit": "Slugs should not contain repeated, leading or trailing dashes: 'Hello,  World!' should become "
               "'hello-world'. Fix it and add a regression test.",
    "todo": "The overdue report lists tasks that are already completed. Completed tasks should never be reported as overdue.",
}


class Run:
    """One agent run on a background thread, handing approvals to the browser."""

    def __init__(self, auto_approve: bool):
        self.lock = threading.Lock()
        self.events: list[str] = []
        self.status = "running"          # running | awaiting_approval | done
        self.pending: dict | None = None
        self.decision = "no"
        self.decided = threading.Event()
        self.cancel = False
        self.auto = auto_approve
        self.outcome = None
        self.agent = None

    def log(self, msg: str) -> None:
        with self.lock:
            self.events.append(msg)
        if self.cancel:
            raise KeyboardInterrupt  # the agent turns this into a clean, resumable 'cancelled' stop

    def approve(self, patch) -> str:
        if self.auto:
            self.log(f"[approve] auto-approved {patch.path}")
            return "yes"
        with self.lock:
            self.pending = {"id": patch.id, "path": patch.path, "diff": patch.diff}
            self.status = "awaiting_approval"
            self.decided.clear()
        while not self.decided.wait(0.5):
            if self.cancel:
                self.decision = "quit"
                break
        with self.lock:
            self.pending, self.status = None, "running"
        self.log(f"[approve] {patch.path}: {self.decision}")
        return self.decision


class App:
    def __init__(self, cfg: dict, args):
        self.cfg, self.args = cfg, args
        self.token = secrets.token_urlsafe(24)
        self.run: Run | None = None
        profile = resolve_profile(cfg, args.profile)
        provider = provider_from_profile(profile, allow_remote=args.allow_remote)  # fail fast, before serving
        self.info = {"profile": profile["name"], "model": provider.model, "local": provider.is_local,
                     "runner": resolve_runner_mode(args.runner or cfg["runner"].get("mode", "auto")),
                     "repo": args.repo, "examples": EXAMPLES}

    # -- actions ------------------------------------------------------------------------------
    def start(self, body: dict) -> tuple[int, dict]:
        if self.run and self.run.status != "done":
            return 409, {"error": "a task is already running"}
        task = (body.get("task") or "").strip()
        repo = os.path.abspath(body.get("repo") or self.args.repo)
        if not task:
            return 400, {"error": "describe the change you want"}
        if not os.path.isdir(repo):
            return 400, {"error": f"repository folder not found: {repo}"}
        run = Run(bool(body.get("auto_approve")))
        args = SimpleNamespace(**{**vars(self.args), "repo": repo, "yes": run.auto})
        try:
            run.agent = build_agent(self.cfg, args, Session.create(repo, task), approver=run.approve, ui=run.log)
        except (ProviderError, RuntimeError, KeyError, PathError) as exc:
            return 400, {"error": str(exc)}
        self.run = run

        def work():
            try:
                run.outcome = run.agent.run(task)
            except Exception as exc:  # surface crashes in the page instead of a silent dead thread
                run.events.append(f"[error] {type(exc).__name__}: {exc}")
            finally:
                run.status = "done"
        threading.Thread(target=work, daemon=True).start()
        return 200, {"session": run.agent.session.id}

    def decide(self, body: dict) -> tuple[int, dict]:
        run = self.run
        if not run or not run.pending or body.get("id") != run.pending["id"]:
            return 409, {"error": "no matching patch is waiting for approval"}
        if body.get("decision") not in ("yes", "no", "quit"):
            return 400, {"error": "decision must be yes, no or quit"}
        run.decision = body["decision"]
        run.decided.set()
        return 200, {}

    def cancel(self) -> tuple[int, dict]:
        if self.run and self.run.status != "done":
            self.run.cancel = True
            self.run.decided.set()
        return 200, {}

    def fixture(self, body: dict) -> tuple[int, dict]:
        name = body.get("name", "shop")
        if name not in EXAMPLES:
            return 400, {"error": f"unknown fixture {name!r}"}
        dest = Path(tempfile.mkdtemp(prefix=f"codeagent-{name}-")) / name
        shutil.copytree(PROJECT_ROOT / "fixtures" / name, dest, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        git_init(dest)
        return 200, {"repo": str(dest), "task": EXAMPLES[name]}

    def state(self, since: int) -> dict:
        run = self.run
        if not run:
            return {"status": "idle", "events": [], "next": 0, "info": self.info}
        with run.lock:
            events = run.events[since:]
            d = run.agent.session.data if run.agent else {}
            return {"status": run.status, "events": events, "next": since + len(events), "pending": run.pending,
                    "state": d.get("state"), "counters": d.get("counters"), "session": d.get("id"),
                    "outcome": asdict(run.outcome) if run.outcome else None, "info": self.info}


class Handler(BaseHTTPRequestHandler):
    server_version = "codeagent-ui"

    def log_message(self, *a):  # keep the terminal quiet
        pass

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def _send(self, code: int, body, ctype="application/json") -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad host"})
        path, _, query = self.path.partition("?")
        if path == "/":
            html = PAGE.read_text(encoding="utf-8").replace("__TOKEN__", self.app.token)
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if path == "/api/state":
            since = int(dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("since", 0) or 0)
            return self._send(200, self.app.state(since))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok() or not secrets.compare_digest(self.headers.get("X-Codeagent-Token", ""), self.app.token):
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "invalid JSON"})
        routes = {"/api/run": self.app.start, "/api/approve": self.app.decide,
                  "/api/cancel": lambda b: self.app.cancel(), "/api/fixture": self.app.fixture}
        if self.path not in routes:
            return self._send(404, {"error": "not found"})
        code, out = routes[self.path](body)
        self._send(code, out)


def make_server(cfg: dict, args, port: int = 0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.app = App(cfg, args)  # type: ignore[attr-defined]
    return server


def cmd_ui(args) -> int:
    cfg = load_config(args.config)
    args.repo = os.path.abspath(args.repo)
    try:
        server = make_server(cfg, args, args.port)
    except (ProviderError, RuntimeError, KeyError) as exc:
        print(f"error: {exc}")
        return 2
    url = f"http://127.0.0.1:{server.server_port}/"
    info = server.app.info  # type: ignore[attr-defined]
    print(f"codeagent ui on {url}  (model {info['model']}, runner {info['runner']}; Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
