"""`broucode ui`: a local, conversation-style web UI over the same controller as the CLI.

The browser is just another approver and event sink. Security: binds 127.0.0.1 only; every
request needs a localhost Host header (blocks DNS rebinding) and every POST the per-launch
token embedded in the page (blocks cross-site requests from other websites).
"""
from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import secrets
import shlex
import shutil
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from collections import Counter
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

from .cli import FIXTURES_DIR, build_agent, git_init, new_project
from .config import load_config, resolve_profile, resolve_runner_mode
from .providers import OpenAICompatProvider, ProviderError, provider_from_profile
from .session import Session, sessions_dir
from .skills import load_skills
from .workspace import Workspace, session_diff
from .workspace import PathError

PAGE = Path(__file__).with_name("ui.html")
AVATAR = Path(__file__).with_name("assets") / "brou.webp"   # the BrouCode symbol, inlined so the page stays self-contained
EXAMPLES = {
    "shop": "Fix the discount calculation so a zero-percent discount preserves the original price. "
            "Add a regression test and run the relevant tests.",
    "textkit": "Slugs should not contain repeated, leading or trailing dashes: 'Hello,  World!' should become "
               "'hello-world'. Fix it and add a regression test.",
    "todo": "The overdue report lists tasks that are already completed. Completed tasks should never be reported as overdue.",
}
MAX_BODY = 4_000_000   # bytes; the largest request the page sends is a review diff
_TAG = re.compile(r"^\[([\w ]+)\]\s?(.*)$", re.S)


def _avatar_uri() -> str:
    return "data:image/webp;base64," + base64.b64encode(AVATAR.read_bytes()).decode() if AVATAR.is_file() else ""


def _sprite_json() -> str:
    path = AVATAR.with_name("brou_sprite.json")
    return path.read_text(encoding="utf-8") if path.is_file() else "null"


class Conversation:
    """One BrouCode session; each user message is a turn that runs on a background thread."""

    def __init__(self, repo: str, auto: bool):
        self.repo, self.auto = repo, auto
        self.lock = threading.Lock()
        self.events: list[dict] = []
        self.status = "idle"              # idle | running | awaiting_approval
        self.pending: dict | None = None
        self.decision = "no"
        self.decided = threading.Event()
        self.cancel = False
        self.agent = None
        self.turn_started = 0.0
        self.preview = ""                 # the model's reply so far, while it is being written

    def on_text(self, text: str) -> None:
        self.preview = text[-1500:]

    def emit(self, kind: str, **data) -> None:
        ev = {"kind": kind, "t": round(time.time(), 2), **data}
        with self.lock:
            self.events.append(ev)
        if self.agent is not None and kind != "config":  # saved with the session so it can be reopened later
            try:
                with open(self.agent.session.dir / "events.jsonl", "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev) + "\n")
            except OSError:
                pass

    def log(self, msg: str) -> None:
        """Agent progress lines ("[tool] search_text ...") become structured events."""
        m = _TAG.match(msg)
        tag, body = (m.group(1), m.group(2)) if m else ("info", msg)
        if tag == "proposed edit":
            path, _, diff = body.partition("\n")
            self.emit("edit", path=path.strip(), diff=diff)
        elif tag == "proposed command":
            self.emit("cmdreq", command=body.strip())
        elif tag == "command":
            head, _, output = body.partition("\n")
            self.emit("command", text=head, output=output[-1500:])
        elif tag == "tool":
            name, _, rest = body.partition(" ")
            self.emit("tool", tool=name, text=rest)
        else:
            self.emit(tag.replace(" ", "_"), text=body)
        if self.cancel:
            raise KeyboardInterrupt  # the agent turns this into a clean, resumable 'cancelled' stop

    def approve(self, req) -> str:
        kind = getattr(req, "kind", "edit")
        if self.auto and kind == "edit":  # auto-accept covers edits only; commands always ask
            self.log(f"[approve] {req.path}: yes (auto-accept)")
            return "yes"
        with self.lock:
            self.pending = {"id": req.id, "kind": kind, "path": req.path, "diff": req.diff,
                            "command": getattr(req, "command", None)}
            self.status = "awaiting_approval"
            self.decided.clear()
        while not self.decided.wait(0.4):
            if self.cancel:
                self.decision = "quit"
                break
        with self.lock:
            self.pending, self.status = None, "running"
        self.log(f"[approve] {req.path}: {self.decision}")
        return self.decision


class App:
    def __init__(self, cfg: dict, args):
        self.cfg, self.args = cfg, args
        self.token = secrets.token_urlsafe(24)
        self.preview_token = secrets.token_urlsafe(18)   # in preview URLs only; it opens no API
        self.conv: Conversation | None = None
        profile = resolve_profile(cfg, args.profile)
        self.provider = provider_from_profile(profile, allow_remote=args.allow_remote)  # fail fast, before serving
        self.info = {"profile": profile["name"], "model": self.provider.model, "local": self.provider.is_local,
                     "runner": resolve_runner_mode(args.runner or cfg["runner"].get("mode", "auto")),
                     "repo": args.repo, "examples": EXAMPLES, "priced": "price_input_per_mtok" in profile
                     or bool(profile.get("extra_body", {}).get("usage")), "preview": self.preview_token,
                     "web": __import__("broucode.web", fromlist=["x"]).backend(cfg.get("web", {}))}
        self._health = (0.0, {"ok": True, "detail": ""})

    def busy(self) -> bool:
        return bool(self.conv and self.conv.status != "idle")

    # -- actions ------------------------------------------------------------------------------
    def send(self, body: dict) -> tuple[int, dict]:
        if not isinstance(body.get("text", ""), str) or not isinstance(body.get("repo") or "", str):
            return 400, {"error": "text and repo must be strings"}
        text = (body.get("text") or "").strip()
        if not text:
            return 400, {"error": "Describe the change you want."}
        if self.busy():
            return 409, {"error": "BrouCode is still working on the last message."}
        conv = self.conv
        repo = os.path.abspath(body.get("repo") or (conv.repo if conv else self.args.repo))
        if body.get("new") or conv is None or conv.repo != repo:
            if not os.path.isdir(repo):
                return 400, {"error": f"Repository folder not found: {repo}"}
            fresh = Conversation(repo, False)
            args = SimpleNamespace(**{**vars(self.args), "repo": repo, "yes": False})
            try:
                fresh.agent = build_agent(self.cfg, args, Session.create(repo, text), approver=fresh.approve, ui=fresh.log)
                fresh.agent.provider.on_text = fresh.on_text
            except (ProviderError, RuntimeError, KeyError, PathError) as exc:
                return 400, {"error": str(exc)}
            self.conv = conv = fresh
        mode = body.get("mode") or ("auto" if body.get("auto_approve") else "ask")
        conv.auto, conv.cancel = mode == "auto", False
        web = self.cfg.get("web", {})
        conv.agent.web = web if mode == "research" or web.get("enabled") else None   # research mode = you allow the web
        if mode == "research" and not text.startswith("/"):
            body = {**body, "display": body.get("display") or text}
            text = f"/research {text}"
        first = conv.agent.session.data["state"] == "INSPECT"
        conv.emit("user", text=body.get("display") or text, mode=mode,
                  turn=0 if first else len(conv.agent.session.data.get("checkpoints") or [0]))
        conv.status, conv.turn_started = "running", time.time()
        plan = mode in ("plan", "review", "research")   # read-only turns
        conv.agent.session.data["review_diff"] = body.get("review_diff") or ""

        def work():
            try:
                out = conv.agent.run(text, plan=plan) if first else conv.agent.follow_up(text, plan=plan)
                if out.summary and not out.sources:   # an answer with sources is shown once, in its result card
                    conv.emit("assistant", text=out.summary)
                conv.emit("result", outcome=asdict(out))
            except Exception as exc:  # show crashes in the page instead of a silent dead thread
                conv.emit("error", text=f"{type(exc).__name__}: {exc}")
            finally:
                conv.status = "idle"
        threading.Thread(target=work, daemon=True).start()
        return 200, {"session": conv.agent.session.id}

    def build(self, body: dict) -> tuple[int, dict]:
        """Run an approved plan as verified milestones (project mode), each one a follow-up turn."""
        from .project import execute_milestones, parse_milestones
        conv = self.conv
        if not conv or not conv.agent:
            return 409, {"error": "Make a plan first (plan mode), then build it."}
        if self.busy():
            return 409, {"error": "BrouCode is still working on the last message."}
        milestones = parse_milestones(body.get("plan", ""))
        if not milestones:
            return 400, {"error": "The plan has no numbered steps to build."}
        mode = body.get("mode") or "ask"
        conv.auto, conv.cancel = mode == "auto", False
        conv.emit("user", text=f"Build the plan step by step ({len(milestones)} milestones).", mode=mode,
                  turn=len(conv.agent.session.data.get("checkpoints") or [0]))
        conv.status, conv.turn_started = "running", time.time()

        def on_outcome(out):
            if out.summary:
                conv.emit("assistant", text=out.summary)
            conv.emit("result", outcome=asdict(out))

        def work():
            try:
                execute_milestones(conv.agent, milestones, conv.agent.session.data["task"], emit=conv.log, on_outcome=on_outcome)
            except Exception as exc:
                conv.emit("error", text=f"{type(exc).__name__}: {exc}")
            finally:
                conv.status = "idle"
        threading.Thread(target=work, daemon=True).start()
        return 200, {"milestones": milestones}

    def decide(self, body: dict) -> tuple[int, dict]:
        conv = self.conv
        if not conv or not conv.pending or body.get("id") != conv.pending["id"]:
            return 409, {"error": "No matching edit is waiting for approval."}
        if body.get("decision") not in ("yes", "no", "quit"):
            return 400, {"error": "decision must be yes, no or quit"}
        conv.decision = body["decision"]
        conv.decided.set()
        return 200, {}

    def cancel(self, body: dict) -> tuple[int, dict]:
        if self.busy():
            self.conv.cancel = True
            self.conv.decided.set()
        return 200, {}

    def mode(self, body: dict) -> tuple[int, dict]:
        if self.conv:
            self.conv.auto = body.get("mode") == "auto" or bool(body.get("auto_approve"))
        return 200, {}

    # -- browsing: skills, files (@ autocomplete), sessions, diff ------------------------------
    def repo(self, query: dict | None = None) -> str:
        q = (query or {}).get("repo")
        return os.path.abspath(q) if q else (self.conv.repo if self.conv else self.args.repo)

    def skills(self, query: dict) -> dict:
        repo = self.repo(query)
        return {"skills": [s.to_json() for s in load_skills(repo if os.path.isdir(repo) else None).values()]}

    def files(self, query: dict) -> dict:
        repo = self.repo(query)
        if not os.path.isdir(repo):
            return {"files": []}
        q = query.get("q", "").lower().replace("\\", "/")
        files = Workspace(repo).list_files(limit=3000)
        dirs = sorted({f.rsplit("/", 1)[0] + "/" for f in files if "/" in f})
        hits = [f for f in dirs + files if q in f.lower()]
        hits.sort(key=lambda f: (not f.lower().split("/")[-1 if not f.endswith("/") else -2].startswith(q.split("/")[-1]), len(f)))
        return {"files": hits[:12]}

    def sessions(self, query: dict) -> dict:
        repo, rows = self.repo(query), []
        for p in sessions_dir().glob("*/state.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if os.path.normcase(d.get("repo_root", "")) == os.path.normcase(repo):
                rows.append({"id": d["id"], "title": d.get("task", "").split("\n")[0][:120], "status": d.get("status"),
                             "created": d.get("created", 0), "current": bool(self.conv and self.conv.agent
                                                                            and self.conv.agent.session.id == d["id"])})
        rows.sort(key=lambda r: -r["created"])
        return {"sessions": rows[:20]}

    def review(self, body: dict) -> tuple[int, dict]:
        """Start a read-only review of this branch's changes (or GitHub PR `pr`) in the current session."""
        from .review import ReviewError, change_to_review, review_request, short_label
        if self.busy():
            return 409, {"error": "BrouCode is still working on the last message."}
        repo = self.repo(body)
        try:
            pr = int(body["pr"]) if body.get("pr") else None
        except (ValueError, TypeError):
            return 400, {"error": "The pull request must be a number, like /review 42."}
        try:
            label, diff = change_to_review(repo, body.get("base") or None, pr)
        except ReviewError as exc:
            return 400, {"error": str(exc)}
        return self.send({"text": review_request(label, diff), "display": short_label(label, diff), "repo": repo, "mode": "review",
                          "review_diff": diff})

    def plugins(self, query: dict) -> dict:
        from .plugins import CATALOG, all_connectors, connector_status, installed
        conns = all_connectors(self.cfg)
        return {"plugins": installed(), "connectors": [connector_status(n, s) for n, s in conns.items()],
                "catalog": [{"key": k, "title": v["title"], "what": v["what"], "added": k in conns,
                             "auth": "oauth" if v.get("auth") == "oauth" else "token" if v.get("secrets") else "none",
                             "secrets": v.get("secrets", []), "help": v.get("help", ""), "remote": bool(v.get("url"))}
                            for k, v in CATALOG.items()]}

    def plugin_change(self, body: dict) -> tuple[int, dict]:
        """Install or remove a plugin. Plugins run on this computer; the page warns before you add one."""
        from .plugins import PluginError, install, remove
        try:
            if body.get("action") == "remove":
                remove(str(body.get("name", "")))
                return 200, self.plugins({})
            added = install(str(body.get("source", "")).strip())
            return 200, {**self.plugins({}), "installed": added}
        except PluginError as exc:
            return 400, {"error": str(exc)}

    def connector_change(self, body: dict) -> tuple[int, dict]:
        from .mcp import start_servers
        from .oauth import OAuthError, begin
        from .plugins import PluginError, add_connector, add_from_catalog, all_connectors, remove_connector
        from .vault import set_secret
        name, action = str(body.get("name", "")), body.get("action")
        secrets_in = body.get("secrets") if isinstance(body.get("secrets"), dict) else {}
        try:
            if action == "remove":
                remove_connector(name)
            elif action == "catalog":
                add_from_catalog(name, {str(k): str(v) for k, v in secrets_in.items() if v})
            elif action == "secret":
                spec = all_connectors(self.cfg).get(name)
                if not spec:
                    return 400, {"error": f"no connector named {name}"}
                for k, v in secrets_in.items():
                    if re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$", str(k)):
                        set_secret(name, str(k), str(v))
            elif action == "login":
                spec = all_connectors(self.cfg).get(name)
                if not spec or not spec.get("url"):
                    return 400, {"error": f"{name} is not a remote connector"}
                host = body.get("host") if body.get("host") in ("127.0.0.1", "localhost") else "127.0.0.1"
                url = begin(name, spec["url"], f"http://{host}:{int(body.get('port') or getattr(self.args, 'port', 8765))}/oauth/callback",
                            body.get("client_id") or None)
                return 200, {"auth_url": url}
            elif body.get("action") == "test":
                spec = all_connectors(self.cfg).get(name)
                if not spec:
                    return 400, {"error": f"no connector named {name}"}
                notes = []
                srv = start_servers({name: spec}, self.repo(body), notes.append).get(name)
                return 200, {"ok": bool(srv), "tools": [t["name"] for t in srv.tools] if srv else [], "detail": notes[0] if notes else ""}
            elif body.get("url"):
                headers = {}
                if body.get("token_name"):   # e.g. MY_TOKEN: sent as "Authorization: Bearer <MY_TOKEN>"
                    headers["Authorization"] = "Bearer ${%s}" % re.sub(r"[^A-Za-z0-9_]", "_", str(body["token_name"]))
                add_connector(name, url=str(body["url"]).strip(), headers=headers, auth="oauth" if body.get("oauth") else None)
            else:
                add_connector(name, shlex.split(str(body.get("command", "")), posix=os.name != "nt"))
            return 200, self.plugins({})
        except (PluginError, OAuthError, ValueError) as exc:
            return 400, {"error": str(exc)}

    def new_project(self, body: dict) -> tuple[int, dict]:
        """An empty folder with git (in ~/broucode-projects unless you give a full path) for a new site or app."""
        if self.busy():
            return 409, {"error": "Stop the current turn first."}
        name = str(body.get("name", "")).strip()
        if not name:
            return 400, {"error": "Give the project a name."}
        dest = Path(name).expanduser()
        if not dest.is_absolute():
            if not re.match(r"^[\w][\w .-]{0,63}$", name):
                return 400, {"error": "Use letters, digits, spaces, dots and dashes in the name (or a full folder path)."}
            dest = Path.home() / "broucode-projects" / name
        try:
            dest = new_project(dest)
        except (RuntimeError, OSError) as exc:
            return 400, {"error": str(exc)}
        except Exception as exc:  # git missing or failing
            return 400, {"error": f"could not create the project: {exc}"}
        self.conv = None
        return 200, {"repo": str(dest)}

    def preview_file(self, rel: str) -> tuple[int, bytes, str]:
        """A file of the current project for the Preview panel (sandboxed: see Handler.do_GET)."""
        rel = urllib.parse.unquote(rel)
        if not rel or rel.endswith("/"):
            rel += "index.html"
        if any(part.startswith(".") for part in rel.split("/")):
            return 404, b"not found", "text/plain"
        try:
            full = Workspace(self.repo()).resolve(rel)
        except PathError:
            return 404, b"not found", "text/plain"
        if os.path.isdir(full):
            full = os.path.join(full, "index.html")
        if not os.path.isfile(full):
            return 404, f"{rel} does not exist yet".encode(), "text/plain; charset=utf-8"
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as fh:
            return 200, fh.read(), ctype + ("; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else "")

    def wrapped(self, query: dict) -> dict:
        """Totals over every saved session, for the Wrapped recap. Read-only."""
        w = {"sessions": 0, "verified": 0, "planned": 0, "lines_added": 0, "lines_removed": 0, "tests_run": 0,
             "tests_passed": 0, "model_calls": 0, "tokens": 0, "wall_s": 0.0, "cost_usd": 0.0, "edits": 0}
        files, skills, repos, hours, tracks = Counter(), Counter(), Counter(), Counter(), []
        for p in sessions_dir().glob("*/state.json"):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                c = d.get("counters", {})
                w["sessions"] += 1
                w["verified"] += d.get("status") == "verified"
                w["planned"] += d.get("status") == "planned"
                for t in d.get("tests", []):
                    w["tests_run"] += 1
                    w["tests_passed"] += bool(t.get("passed"))
                w["model_calls"] += int(c.get("model_calls", 0))
                w["tokens"] += int(c.get("prompt_tokens", 0)) + int(c.get("completion_tokens", 0))
                w["wall_s"] += float(c.get("wall_s", 0))
                w["cost_usd"] += float(c.get("cost_usd", 0))
                for patch in d.get("patches", []):
                    if patch.get("status") != "applied":
                        continue
                    w["edits"] += 1
                    files[patch.get("path", "?")] += 1
                    for line in patch.get("diff", "").splitlines():
                        w["lines_added"] += line.startswith("+") and not line.startswith("+++")
                        w["lines_removed"] += line.startswith("-") and not line.startswith("---")
                repos[os.path.basename(d.get("repo_root", "").rstrip("/\\")) or "?"] += 1
                hours[time.localtime(d.get("created", 0)).tm_hour] += 1
                tracks.append({"title": d.get("task", "").split("\n")[0][:80], "status": d.get("status"),
                               "wall_s": float(c.get("wall_s", 0)), "created": d.get("created", 0)})
                for line in (p.parent / "trace.jsonl").read_text(encoding="utf-8").splitlines():
                    if '"event": "skill"' in line:
                        skills[json.loads(line).get("name", "?")] += 1
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        tracks.sort(key=lambda t: -t["created"])
        return {**w, "top_files": files.most_common(5), "top_skills": skills.most_common(5),
                "top_repos": repos.most_common(5), "hours": [hours[h] for h in range(24)], "tracks": tracks[:10],
                "model": self.info.get("model", "")}

    def diff(self, query: dict) -> dict:
        if not self.conv or not self.conv.agent:
            return {"diff": ""}
        a = self.conv.agent
        return {"diff": session_diff(a.ws, a.session.data["originals"])}

    def open(self, body: dict) -> tuple[int, dict]:
        """Reopen a saved session (like /resume): replay its transcript, then continue it."""
        if self.busy():
            return 409, {"error": "Stop the current turn first."}
        try:
            session = Session.load(str(body.get("session", "")))
        except (OSError, ValueError):
            return 404, {"error": "Session not found."}
        repo = session.data["repo_root"]
        if not os.path.isdir(repo):
            return 400, {"error": f"The repository for that session no longer exists: {repo}"}
        conv = Conversation(repo, False)
        args = SimpleNamespace(**{**vars(self.args), "repo": repo, "yes": False})
        try:
            agent = build_agent(self.cfg, args, session, approver=conv.approve, ui=conv.log)
            agent.provider.on_text = conv.on_text
        except (ProviderError, RuntimeError, KeyError, PathError) as exc:
            return 400, {"error": str(exc)}
        conv.events = []
        ev_file = session.dir / "events.jsonl"
        if ev_file.exists():
            conv.events = [json.loads(l) for l in ev_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        else:  # sessions from the CLI: rebuild a minimal transcript
            conv.events = [{"kind": "user", "text": t} for t in [session.data["task"].split("\nFollow-up: ")[0]]]
            if session.data.get("final_summary"):
                conv.events.append({"kind": "assistant", "text": session.data["final_summary"]})
        conv.agent = agent
        self.conv = conv
        if session.data.get("status") == "running":  # it was interrupted: re-check the disk and continue
            conv.emit("info", text="This session was interrupted. Re-checking the files and continuing.")
            conv.status, conv.turn_started = "running", time.time()

            def work():
                try:
                    out = agent.resume()
                    conv.emit("result", outcome=asdict(out))
                except Exception as exc:
                    conv.emit("error", text=f"{type(exc).__name__}: {exc}")
                finally:
                    conv.status = "idle"
            threading.Thread(target=work, daemon=True).start()
        return 200, {"repo": repo, "session": session.id}

    def undo(self, body: dict) -> tuple[int, dict]:
        if not self.conv or not self.conv.agent:
            return 409, {"error": "Nothing to undo yet."}
        if self.busy():
            return 409, {"error": "Wait for the current turn to finish (or stop it) before undoing."}
        try:
            turn = int(body.get("turn", 0))
        except (TypeError, ValueError):
            return 400, {"error": "turn must be a number"}
        result = self.conv.agent.undo(turn)
        self.conv.emit("undo", **result)
        return 200, result

    def new(self, body: dict) -> tuple[int, dict]:
        if self.busy():
            return 409, {"error": "Stop the current turn first."}
        self.conv = None
        return 200, {}

    def fixture(self, body: dict) -> tuple[int, dict]:
        name = body.get("name", "shop")
        if name not in EXAMPLES:
            return 400, {"error": f"unknown demo repository {name!r}"}
        dest = Path(tempfile.mkdtemp(prefix=f"broucode-{name}-")) / name
        shutil.copytree(FIXTURES_DIR / name, dest, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        git_init(dest)
        return 200, {"repo": str(dest), "task": EXAMPLES[name]}

    def health(self) -> dict:
        when, cached = self._health
        if time.time() - when < 15 or (self.conv and self.conv.status != "idle"):
            return cached  # never probe during a run: llama.cpp cancels a streaming reply when another request arrives
        result = {"ok": True, "detail": "scripted"}
        if isinstance(self.provider, OpenAICompatProvider):
            try:
                models = self.provider.list_models()
                result = {"ok": True, "detail": f"{len(models)} model(s) served"}
            except ProviderError as exc:
                result = {"ok": False, "detail": str(exc)}
        self._health = (time.time(), result)
        return result

    def state(self, since: int) -> dict:
        conv = self.conv
        base = {"info": self.info, "status": "idle", "events": [], "next": 0, "pending": None, "live": None,
                "repo": self.args.repo, "auto": False, "session": None, "plan": False}
        if not conv:
            return base
        with conv.lock:
            events = conv.events[since:]
            d = conv.agent.session.data if conv.agent else {}
            c = d.get("counters", {})
            live = {"state": d.get("state"), "elapsed": round(time.time() - conv.turn_started, 1) if conv.status != "idle" else None,
                    "calls": c.get("model_calls", 0), "tokens_in": c.get("prompt_tokens", 0),
                    "tokens_out": c.get("completion_tokens", 0), "cost": c.get("cost_usd", 0.0), "tests": c.get("test_runs", 0),
                    "preview": conv.preview if d.get("state") == "MODEL" and conv.status == "running" else "",
                    "estimated": bool(c.get("tokens_estimated"))}
            return {**base, "status": conv.status, "events": events, "next": since + len(events), "pending": conv.pending,
                    "live": live, "repo": conv.repo, "auto": conv.auto, "session": d.get("id")}


class Handler(BaseHTTPRequestHandler):
    server_version = "broucode-ui"

    def log_message(self, *a):  # keep the terminal quiet
        pass

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def _send(self, code: int, body, ctype="application/json", csp: str | None = None) -> None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", csp or
                         "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src 'self' data:; "
                         "frame-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self) -> bool:
        return self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost")

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "bad host"})
        path, _, query = self.path.partition("?")
        if path == "/":
            html = PAGE.read_text(encoding="utf-8").replace("__TOKEN__", self.app.token).replace("__BROU__", _avatar_uri()).replace("__SPRITE__", _sprite_json())
            return self._send(200, html.encode(), "text/html; charset=utf-8")
        if path == "/api/state":
            params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
            since = params.get("since", "0")
            return self._send(200, self.app.state(max(0, int(since)) if since.isdigit() else 0))
        if path == "/api/health":
            return self._send(200, self.app.health())
        prefix = f"/preview/{self.app.preview_token}/"
        if path.startswith(prefix):
            # the generated site runs sandboxed: a unique origin, so its scripts cannot call this API or read the page
            code, data, ctype = self.app.preview_file(path[len(prefix):])
            return self._send(code, data, ctype, csp="sandbox allow-scripts allow-forms allow-modals allow-popups")   # no frame-ancestors: VS Code frames the app
        if path == "/oauth/callback":
            from .oauth import OAuthError, complete
            q = dict(urllib.parse.parse_qsl(query))
            try:   # the unguessable, single-use state ties this redirect to a sign-in started from this page
                if "code" not in q:
                    raise OAuthError(q.get("error_description") or q.get("error") or "no authorization code")
                msg = f"Signed in to {complete(q.get('state', ''), q['code'])}. You can close this tab and go back to BrouCode."
            except OAuthError as exc:
                msg = f"Sign-in failed: {exc}"
            return self._send(200, f"<!doctype html><meta charset=utf-8><title>BrouCode sign-in</title>"
                              f"<p style='font:16px system-ui;margin:3em'>{__import__('html').escape(msg)}</p>".encode(),
                              "text/html; charset=utf-8")
        params = {k: urllib.parse.unquote_plus(v) for k, v in (p.split("=", 1) for p in query.split("&") if "=" in p)}
        browse = {"/api/skills": self.app.skills, "/api/files": self.app.files, "/api/sessions": self.app.sessions,
                  "/api/wrapped": self.app.wrapped, "/api/plugins": self.app.plugins,
                  "/api/diff": self.app.diff}
        if path in browse:
            return self._send(200, browse[path](params))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok() or not secrets.compare_digest(self.headers.get("X-BrouCode-Token", ""), self.app.token):
            return self._send(403, {"error": "forbidden"})
        size = self.headers.get("Content-Length") or "0"
        if not size.isdigit() or int(size) > MAX_BODY:
            return self._send(413 if size.isdigit() else 400, {"error": "request body missing or too large"})
        try:
            body = json.loads(self.rfile.read(int(size)) or b"{}")
        except ValueError:   # bad JSON or bad UTF-8
            return self._send(400, {"error": "invalid JSON"})
        a = self.app
        routes = {"/api/send": a.send, "/api/approve": a.decide, "/api/cancel": a.cancel, "/api/mode": a.mode,
                  "/api/undo": a.undo, "/api/new": a.new, "/api/fixture": a.fixture, "/api/open": a.open,
                  "/api/build": a.build, "/api/review": a.review, "/api/plugins": a.plugin_change,
                  "/api/connectors": a.connector_change, "/api/project": a.new_project}
        if self.path not in routes:
            return self._send(404, {"error": "not found"})
        code, out = routes[self.path](body if isinstance(body, dict) else {})
        self._send(code, out)

    def handle_one_request(self):
        # any unexpected error answers 500 with the reason, so the page can show it instead of losing contact
        try:
            super().handle_one_request()
        except Exception as exc:   # noqa: BLE001 - the last line of defence for one request
            try:
                self._send(500, {"error": f"BrouCode hit an internal error: {type(exc).__name__}: {exc}"})
            except OSError:
                pass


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
    except OSError as exc:
        print(f"error: cannot listen on 127.0.0.1:{args.port} ({exc}); try --port 0")
        return 2
    url = f"http://127.0.0.1:{server.server_port}/"
    info = server.app.info  # type: ignore[attr-defined]
    print(f"BrouCode UI on {url}  (model {info['model']}, runner {info['runner']}; Ctrl+C to stop)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
