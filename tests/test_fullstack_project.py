"""BrouCode builds a whole full-stack project in a new folder: backend, frontend, tests, Docker, docker-compose, CI.

The model is scripted (this checks BrouCode, not model quality): every file goes through a reviewed edit, the
controller's verification must pass, and then the generated app is run for real: its API answers over HTTP and it
serves its own frontend.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from broucode.agent import Agent, Budgets, Options
from broucode.cli import new_project
from broucode.providers import ScriptedProvider
from broucode.runner import Runner
from broucode.session import Session
from broucode.skills import load_skills
from broucode.workspace import Workspace
from tests.test_agent_integration import TEST_CMD

FILES = {
    "app/__init__.py": "",
    "app/store.py": '''"""In-memory to-do store, safe to use from the server's threads."""
import itertools
import threading


class TodoStore:
    def __init__(self):
        self._items, self._ids, self._lock = {}, itertools.count(1), threading.Lock()

    def list(self):
        with self._lock:
            return [dict(t) for t in self._items.values()]

    def add(self, title):
        title = (title or "").strip() if isinstance(title, str) else ""
        if not title:
            raise ValueError("title is required")
        if len(title) > 200:
            raise ValueError("title is longer than 200 characters")
        with self._lock:
            tid = next(self._ids)
            self._items[tid] = {"id": tid, "title": title, "done": False}
            return dict(self._items[tid])

    def complete(self, tid):
        with self._lock:
            self._items[tid]["done"] = True     # KeyError: no such to-do
            return dict(self._items[tid])

    def delete(self, tid):
        with self._lock:
            del self._items[tid]
''',
    "app/server.py": '''"""JSON API for the to-do store, plus the frontend in web/. Run with: python -m app.server"""
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.store import TodoStore

WEB = Path(__file__).resolve().parent.parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript"}
ITEM = re.compile(r"^/api/todos/(\\d+)(/complete)?$")


def make_handler(store):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _json(self, code, body):
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path == "/api/todos":
                return self._json(200, store.list())
            name = "index.html" if self.path in ("/", "") else self.path.lstrip("/")
            path = (WEB / name).resolve()
            if WEB not in path.parents or not path.is_file():
                return self._json(404, {"error": "not found"})
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", TYPES.get(path.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            m = ITEM.match(self.path)
            try:
                if self.path == "/api/todos":
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                    return self._json(201, store.add(body.get("title")))
                if m and m.group(2):
                    return self._json(200, store.complete(int(m.group(1))))
            except (ValueError, AttributeError) as exc:
                return self._json(400, {"error": str(exc)})
            except KeyError:
                return self._json(404, {"error": "no such to-do"})
            self._json(404, {"error": "not found"})

        def do_DELETE(self):
            m = ITEM.match(self.path)
            try:
                if m and not m.group(2):
                    store.delete(int(m.group(1)))
                    return self._json(204, {})
            except KeyError:
                return self._json(404, {"error": "no such to-do"})
            self._json(404, {"error": "not found"})
    return Handler


def make_server(host="127.0.0.1", port=8000, store=None):
    return ThreadingHTTPServer((host, port), make_handler(store or TodoStore()))


if __name__ == "__main__":
    server = make_server(os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8000")))
    print(f"to-do app on http://{server.server_address[0]}:{server.server_port}/", flush=True)
    server.serve_forever()
''',
    "tests/__init__.py": "",
    "tests/test_store.py": '''import pytest

from app.store import TodoStore


def test_add_complete_delete():
    s = TodoStore()
    t = s.add("  buy milk ")
    assert t == {"id": 1, "title": "buy milk", "done": False}
    assert s.complete(1)["done"] is True
    s.delete(1)
    assert s.list() == []


@pytest.mark.parametrize("bad", ["", "   ", None, 5, "x" * 201])
def test_rejects_bad_titles(bad):
    with pytest.raises(ValueError):
        TodoStore().add(bad)


def test_unknown_ids():
    with pytest.raises(KeyError):
        TodoStore().complete(99)
    with pytest.raises(KeyError):
        TodoStore().delete(99)
''',
    "tests/test_api.py": '''import json
import threading
import urllib.error
import urllib.request

import pytest

from app.server import make_server


@pytest.fixture
def base():
    server = make_server(port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def call(url, method="GET", body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_api_round_trip(base):
    assert call(base + "/api/todos") == (200, b"[]")
    code, body = call(base + "/api/todos", "POST", {"title": "ship it"})
    assert code == 201 and json.loads(body)["id"] == 1
    assert json.loads(call(base + "/api/todos/1/complete", "POST")[1])["done"] is True
    assert call(base + "/api/todos/1", "DELETE")[0] == 204
    assert call(base + "/api/todos/1", "DELETE")[0] == 404


def test_bad_requests(base):
    assert call(base + "/api/todos", "POST", {"title": ""})[0] == 400
    assert call(base + "/api/todos", "POST", ["not", "an", "object"])[0] == 400
    assert call(base + "/api/todos/7/complete", "POST")[0] == 404
    assert call(base + "/../app/store.py")[0] == 404


def test_serves_the_frontend(base):
    code, html = call(base + "/")
    assert code == 200 and b"<title>To-do</title>" in html
    assert call(base + "/app.js")[0] == 200 and call(base + "/style.css")[0] == 200
''',
    "web/index.html": '''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>To-do</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<main>
  <h1>To-do</h1>
  <form id="add"><label for="title">New to-do</label><input id="title" maxlength="200" required><button>Add</button></form>
  <ul id="list" aria-live="polite"></ul>
</main>
<script src="app.js"></script>
</body>
</html>
''',
    "web/style.css": ''':root { --ink: #1d1a17; --bg: #f7f5f2; --accent: #4f46e5; font-family: system-ui, sans-serif; }
body { margin: 0; background: var(--bg); color: var(--ink); }
main { max-width: 560px; margin: 8vh auto; padding: 0 16px; }
form { display: flex; gap: 8px; } input { flex: 1; padding: 10px; } button { padding: 10px 14px; }
li.done span { text-decoration: line-through; opacity: .6; }
''',
    "web/app.js": '''const list = document.getElementById("list");
async function load() {
  const todos = await (await fetch("/api/todos")).json();
  list.replaceChildren(...todos.map((t) => {
    const li = document.createElement("li"); li.className = t.done ? "done" : "";
    const span = document.createElement("span"); span.textContent = t.title;
    const done = document.createElement("button"); done.textContent = "Done";
    done.onclick = async () => { await fetch(`/api/todos/${t.id}/complete`, { method: "POST" }); load(); };
    li.append(span, " ", done); return li;
  }));
}
document.getElementById("add").onsubmit = async (e) => {
  e.preventDefault(); const input = document.getElementById("title");
  await fetch("/api/todos", { method: "POST", body: JSON.stringify({ title: input.value }) });
  input.value = ""; load();
};
load();
''',
    "Dockerfile": '''FROM python:3.12-slim
WORKDIR /srv
COPY app ./app
COPY web ./web
ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
USER nobody
CMD ["python", "-m", "app.server"]
''',
    ".dockerignore": ".git\n__pycache__\n.pytest_cache\ntests\n",
    "docker-compose.yml": '''services:
  web:
    build: .
    ports:
      - "8000:8000"
''',
    ".github/workflows/ci.yml": '''name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install pytest
      - run: python -m pytest -q
  docker:
    runs-on: ubuntu-latest
    needs: test
    steps:
      - uses: actions/checkout@v4
      - run: docker build -t todo .
''',
    "README.md": '''# To-do

Run it: `python -m app.server`, then open http://127.0.0.1:8000/.
Tests: `python -m pytest -q`. Docker: `docker compose up --build`.
''',
}


def build_project(tmp_path):
    repo = new_project(tmp_path / "todo-app")
    script = [{"tool": "propose_patch", "args": {"path": p, "create": True, "edits": [{"old": "", "new": c}]}} for p, c in FILES.items()]
    script += [{"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "Built the to-do app."}}]
    ws = Workspace(repo)
    log = []
    agent = Agent(ws, ScriptedProvider(script), Runner(ws, TEST_CMD, mode="local", timeout_s=120), Session.create(str(repo), "build"),
                  lambda p: "yes", Budgets(max_model_calls=40), Options(repo_map=False), ui=log.append, skills=load_skills(repo))
    return repo, agent.run("/build-app " + "a to-do web app with an API, a frontend, tests, Docker and CI"), log


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_builds_and_verifies_a_full_stack_project(tmp_path):
    repo, out, log = build_project(tmp_path)
    assert out.status == "verified", (out.stop_reason, out.unresolved, log[-5:])
    assert out.counters["patches_applied"] == len(FILES)
    assert sorted(str(p.relative_to(repo)).replace(os.sep, "/") for p in repo.rglob("*")
                  if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts) == sorted(FILES)
    assert "passed" in subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=repo,
                                      capture_output=True, text=True).stdout
    # what BrouCode adds on top of the tests: every page's links resolve, config files are well-formed
    assert "site check passed" in out.stop_reason or "site check" not in out.stop_reason
    assert any("[verify]" in m and "site check passed" in m for m in log), log[-6:]


def test_the_generated_app_runs_and_serves_its_frontend(tmp_path):
    repo, out, _ = build_project(tmp_path)
    assert out.status == "verified"
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "app.server"], cwd=repo, env={**os.environ, "PORT": str(port)},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        base = f"http://127.0.0.1:{port}"
        for _ in range(50):
            try:
                urllib.request.urlopen(base + "/api/todos", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        req = urllib.request.Request(base + "/api/todos", data=json.dumps({"title": "from the real process"}).encode(), method="POST")
        assert json.loads(urllib.request.urlopen(req, timeout=5).read())["title"] == "from the real process"
        assert json.loads(urllib.request.urlopen(base + "/api/todos", timeout=5).read())[0]["done"] is False
        assert b'<script src="app.js">' in urllib.request.urlopen(base + "/", timeout=5).read()
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_ci_and_docker_files_match_the_project(tmp_path):
    repo, out, _ = build_project(tmp_path)
    ci = (repo / ".github/workflows/ci.yml").read_text()
    assert "python -m pytest" in ci and "docker build" in ci            # CI runs the same tests the controller verified
    docker = (repo / "Dockerfile").read_text().splitlines()
    assert docker[0].startswith("FROM ") and any(l.startswith("CMD ") and "app.server" in l for l in docker)
    assert "build: ." in (repo / "docker-compose.yml").read_text()


def test_project_check_catches_what_the_tests_miss():
    import tempfile
    from broucode.web import config_problems, project_check
    root = Path(tempfile.mkdtemp())
    for f, text in {"package.json": '{"name": "x",}', "tsconfig.json": '{// comments are fine here\n}', "ok.json": '{"a": [1]}',
                    "compose.yml": "services:\n\tweb: {}\n", "ci.yml": "on: push\njobs: {}\n",
                    "Dockerfile": "# syntax=docker/dockerfile:1\nARG V=3.12\nFROM python:$V\nCOPY app \\\n  ./app\nCOPY --from=build /out /out\nCOPY *.txt ./\nADD https://x.example/f /f\nCOPY missing/ ./m\n",
                    "docker/Dockerfile.dev": "RUN echo first\n", "app/x.py": ""}.items():
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text(text)
    problems, n = config_problems(str(root), ["package.json", "tsconfig.json", "ok.json", "compose.yml", "ci.yml", "Dockerfile",
                                              "docker/Dockerfile.dev", "app/x.py"])
    assert n == 6
    assert problems[0].startswith("package.json: invalid JSON at line 1: ")   # the wording differs between Python versions
    assert problems[1:] == ["compose.yml: line 2 is indented with a tab; YAML allows only spaces",
                        "Dockerfile: COPY missing/: no such file or folder next to the Dockerfile",
                        "docker/Dockerfile.dev: the first instruction must be FROM"]
    (root / "index.html").write_text('<script src="app.js"></script>')
    ok, msg = project_check(str(root), ["index.html", "ok.json"])
    assert not ok and msg == "project check failed:\nindex.html: app.js not found"
    assert project_check(str(root), ["app/x.py"]) == (True, "")


def test_broken_frontend_and_config_are_sent_back_even_when_tests_pass(tmp_path):
    repo = new_project(tmp_path / "todo-app")
    broken = {k: v for k, v in FILES.items() if k != "web/app.js"}                 # the page loads app.js, which was never written
    broken["Dockerfile"] = FILES["Dockerfile"].replace("COPY web ./web", "COPY frontend ./web")
    broken["docker-compose.yml"] = FILES["docker-compose.yml"].replace("    ports:", "\tports:")
    broken["tests/test_api.py"] = FILES["tests/test_api.py"].replace(
        '    assert call(base + "/app.js")[0] == 200 and call(base + "/style.css")[0] == 200\n', "")   # tests that don't notice
    create = lambda p, c: {"tool": "propose_patch", "args": {"path": p, "create": True, "edits": [{"old": "", "new": c}]}}  # noqa: E731
    script = [create(p, c) for p, c in broken.items()] + [{"tool": "finish", "args": {"summary": "done"}},
              create("web/app.js", FILES["web/app.js"]),
              {"tool": "read_file", "args": {"path": "Dockerfile"}},
              {"tool": "propose_patch", "args": {"path": "Dockerfile", "edits": [{"old": "COPY frontend ./web", "new": "COPY web ./web"}]}},
              {"tool": "read_file", "args": {"path": "docker-compose.yml"}},
              {"tool": "propose_patch", "args": {"path": "docker-compose.yml", "edits": [{"old": "\tports:", "new": "    ports:"}]}},
              {"tool": "finish", "args": {"summary": "fixed"}}]
    ws = Workspace(repo)
    agent = Agent(ws, ScriptedProvider(script), Runner(ws, TEST_CMD, mode="local", timeout_s=120), Session.create(str(repo), "build"),
                  lambda p: "yes", Budgets(max_model_calls=40), Options(repo_map=False), ui=lambda m: None)
    out = agent.run("build the to-do app")
    feedback = next(m["content"] for m in agent.session.data["messages"] if "Not finished: the tests pass, but" in (m["content"] or ""))
    assert "index.html: app.js not found" in feedback and "COPY frontend" in feedback and "docker-compose.yml: line 4 is indented with a tab" in feedback
    assert out.status == "verified" and "site check passed" in out.stop_reason and "config file(s) well-formed" in out.stop_reason


def test_a_new_project_is_built_not_searched(tmp_path):
    # the real 4B model spent a milestone searching an empty folder for code it had not written yet
    repo = new_project(tmp_path / "empty")
    script = [{"tool": "search_text", "args": {"pattern": "store"}}, {"tool": "list_files", "args": {}},
              {"tool": "propose_patch", "args": {"path": "app/store.py", "create": True, "edits": [{"old": "", "new": "ITEMS = []\n"}]}},
              {"tool": "search_text", "args": {"pattern": "def add"}}, {"tool": "finish", "args": {"summary": "s"}}]
    ws = Workspace(repo)
    agent = Agent(ws, ScriptedProvider(script), Runner(ws, TEST_CMD, mode="local", timeout_s=60), Session.create(str(repo), "x"),
                  lambda p: "yes", Budgets(), Options(repo_map=False), ui=lambda m: None)
    agent.run("Create an in-memory to-do store with tests.")
    msgs = [m["content"] or "" for m in agent.session.data["messages"]]
    assert "This folder is empty: it is a new project" in msgs[1]
    assert "This project has no files yet: if what you need does not exist yet, create it" in msgs[3]
    assert "(none) This project has no files yet" in msgs[5]
    assert "The whole project is: app/store.py." in msgs[9]
