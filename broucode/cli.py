"""Thin CLI: argument parsing, wiring, and terminal approval. No agent logic lives here."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .agent import Agent, Budgets, Options, Outcome
from .config import load_config, resolve_profile, resolve_runner_mode
from .mascot import banner
from .mcp import start_servers
from .plugins import all_connectors
from .providers import ProviderError, is_loopback_url, provider_from_profile
from .runner import Runner
from .session import Session, sessions_dir
from .skills import load_project_notes, load_skills
from .workspace import Patch, Workspace

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# an installed wheel carries the demo repositories inside the package; a source checkout has them at the root
FIXTURES_DIR = next((d for d in (Path(__file__).resolve().parent / "fixtures", PROJECT_ROOT / "fixtures") if d.is_dir()),
                    PROJECT_ROOT / "fixtures")


PROGRESS = {"stream": None}  # set to sys.stderr by `run --json` so stdout carries only the JSON document


def _out(msg: str) -> None:
    stream = PROGRESS["stream"] or sys.stdout
    try:
        print(msg, flush=True, file=stream)
    except UnicodeEncodeError:  # legacy Windows code pages
        print(msg.encode("ascii", "replace").decode(), flush=True, file=stream)


def make_approver(auto: bool):
    def approve(req) -> str:
        command = getattr(req, "kind", "edit") == "command"
        if auto and not command:  # --yes / auto-accept covers edits; commands always ask unless allow-listed
            _out(f"[approve] auto-approved {req.path} (--yes)")
            return "yes"
        if not sys.stdin.isatty():
            _out(f"[approve] no interactive terminal; {'command' if command else 'patch'} rejected")
            return "no"
        question = f"Run `{req.command}`?" if command else f"Apply this patch to {req.path}?"
        while True:
            ans = input(f"{question} [y]es / [n]o / [q]uit: ").strip().lower()
            if ans in ("y", "yes"):
                return "yes"
            if ans in ("n", "no"):
                return "no"
            if ans in ("q", "quit"):
                return "quit"
    return approve


def build_runner(cfg: dict, ws: Workspace, args) -> Runner:
    rc = cfg["runner"]
    mode = resolve_runner_mode(getattr(args, "runner", None) or rc.get("mode", "auto"))
    test_cmd = rc["test_command"]
    if getattr(args, "test_cmd", None):
        test_cmd = args.test_cmd.split()
        if "{target}" not in test_cmd:
            test_cmd.append("{target}")
    runner = Runner(ws, test_cmd, mode=mode, image=rc.get("image", ""), timeout_s=int(rc.get("timeout_s", 120)),
                    max_output_bytes=int(rc.get("max_output_bytes", 64000)))
    ok, why = runner.available()
    if not ok:   # say so once, instead of every test run failing with "file not found"
        raise RuntimeError(f"{why}: install it, or run tests without a sandbox with --runner local "
                           f"(or [runner] mode = \"local\" in your config)")
    return runner


def build_agent(cfg: dict, args, session: Session, approver=None, ui=_out) -> Agent:
    ws = Workspace(args.repo)
    profile = resolve_profile(cfg, args.profile)
    provider = provider_from_profile(profile, allow_remote=args.allow_remote)
    if not provider.is_local:
        _out(f"[warning] remote inference selected: repository content will be sent to {profile.get('base_url_env') or profile.get('base_url')}")
    runner = build_runner(cfg, ws, args)
    budgets = Budgets(**_known(Budgets, cfg.get("budgets", {}), "budgets"))
    if args.max_calls:
        budgets.max_model_calls = args.max_calls
    opts = Options(**_known(Options, cfg.get("options", {}), "options"))
    if profile.get("edit_format") and "edit_format" not in cfg.get("options", {}):
        opts.edit_format = profile["edit_format"]  # the edit format is coupled to the model's decoding mode
    auto = args.yes or cfg.get("approval", {}).get("edits") == "auto"
    skills = load_skills(ws.root)
    notes = load_project_notes(ws.root)
    ui(f"[config] profile={profile['name']} model={provider.model} runner={runner.mode} session={session.id} "
       f"skills={len(skills)}{' project-notes=yes' if notes else ''}")
    mcp = start_servers(all_connectors(cfg), str(ws.root), ui)
    web = cfg.get("web", {}) if getattr(args, "web", False) or cfg.get("web", {}).get("enabled") else None
    return Agent(ws, provider, runner, session, approver or make_approver(auto), budgets, opts, ui=ui,
                 skills=skills, project_notes=notes, permissions=cfg.get("permissions", {}), mcp=mcp,
                 hooks=cfg.get("hooks", {}), web=web)


def _known(cls, values: dict, section: str) -> dict:
    fields = set(cls.__dataclass_fields__)
    for k in set(values) - fields:
        _out(f"[config] ignoring unknown key [{section}] {k}")
    return {k: v for k, v in values.items() if k in fields}


def report(outcome: Outcome) -> int:
    _out("\n" + "=" * 70)
    _out(f"RESULT: {outcome.status.upper()} - {outcome.stop_reason}")
    _out("=" * 70)
    _out("Final diff:" if outcome.diff else "Final diff: (no changes)")
    if outcome.diff:
        _out(outcome.diff.rstrip())
    _out("\nTests executed:")
    for t in outcome.tests:
        _out(f"  [{t['by']:>10}] {' '.join(t['command'][-4:])} -> exit {t['exit_code']} ({t['duration_s']}s)"
             f"{' TIMEOUT' if t['timed_out'] else ''}")
    if not outcome.tests:
        _out("  (none)")
    c = outcome.counters
    _out(f"\nUsage: {c['model_calls']} model calls, {c['prompt_tokens']} input + {c['completion_tokens']} output tokens, "
         f"{c['tool_calls']} tool calls, {c['format_errors']} invalid actions, {c['repairs']} repair cycles, "
         f"model {c['model_time_s']:.1f}s, tests {c['test_time_s']:.1f}s, wall {c['wall_s']:.1f}s")
    if c.get("cost_usd"):
        _out(f"Cost: ${c['cost_usd']:.4f}")
    if outcome.summary:
        _out(f"Model summary: {outcome.summary}")
    if outcome.sources:
        _out("Sources:\n" + "\n".join(f"  [{i}] {s['title'] or s['url']} - {s['url']}" for i, s in enumerate(outcome.sources, 1)))
    if outcome.unresolved:
        _out("Unresolved:")
        for u in outcome.unresolved:
            _out(f"  - {u}")
    _out(f"Session: {outcome.session_id} (trace: {sessions_dir() / outcome.session_id / 'trace.jsonl'})")
    return 0 if outcome.status in ("verified", "planned") else 1


CHAT_HELP = """Type a change in plain language and press Enter. Replies continue the same session.
  @path      attach a file (or @folder/)       /<skill> use a skill, e.g. /fix-bug the cart total is wrong
  /skills    list skills                       /plan    toggle plan mode (read-only, ends with a plan)
  /diff      show everything changed so far    /undo    put changed files back as they were
  /rewind    undo only what your last message changed
  /new       start a fresh session             /exit    quit (Ctrl+C stops a running step)"""


def cmd_chat(args) -> int:
    """Interactive mode: `broucode` with no subcommand. A conversation, not a one-shot run."""
    from .workspace import session_diff
    cfg = load_config(args.config)
    args.repo = os.path.abspath(args.repo)
    try:
        prof = resolve_profile(cfg, args.profile)
        where = "local" if is_loopback_url(prof.get("base_url", "")) or prof.get("kind") == "scripted" else "remote"
        model = f"{prof.get('model') or prof['name']} ({where})"
    except KeyError as exc:
        model = str(exc)
    banner(["\x1b[1;38;2;255;46;136mBROU\x1b[38;2;255;210;63mCODE\x1b[0m  open-model coding agent", "",
            f"model  {model}", f"repo   {args.repo}"])
    _out(CHAT_HELP)
    agent, plan = None, False
    while True:
        try:
            line = input("\n[plan] > " if plan else "\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            _out("")
            return 0
        if not line:
            continue
        if line in ("/exit", "/quit"):
            return 0
        if line == "/help":
            _out(CHAT_HELP)
        elif line == "/skills":
            for sk in load_skills(args.repo).values():
                _out(f"  /{sk.name:<18} {sk.description}")
        elif line == "/plan":
            plan = not plan
            _out(f"[plan mode {'on: read-only, ends with a plan' if plan else 'off'}]")
        elif line == "/new":
            agent = None
            _out("[new session] the next message starts fresh")
        elif line in ("/diff", "/undo", "/rewind"):
            if agent is None:
                _out("nothing changed yet")
            elif line == "/diff":
                _out(session_diff(agent.ws, agent.session.data["originals"]) or "(no changes)")
            else:
                r = agent.undo(len(agent.session.data.get("checkpoints") or [0]) - 1 if line == "/rewind" else 0)
                _out(f"[{line[1:]}] restored: {', '.join(r['restored']) or 'nothing'}"
                     + (f"; skipped (changed since BrouCode wrote them): {', '.join(r['skipped'])}" if r["skipped"] else ""))
        elif agent is None:
            try:
                agent = build_agent(cfg, args, Session.create(args.repo, line))
            except (ProviderError, RuntimeError, KeyError) as exc:
                _out(f"error: {exc}")
                return 2
            report(agent.run(line, plan=plan))
        else:
            report(agent.follow_up(line, plan=plan))


def cmd_run(args) -> int:
    if args.json:
        PROGRESS["stream"] = sys.stderr
    cfg = load_config(args.config)
    args.repo = os.path.abspath(args.repo)
    session = Session.create(args.repo, args.task)
    try:
        agent = build_agent(cfg, args, session)
    except (ProviderError, RuntimeError, KeyError) as exc:
        _out(f"error: {exc}")
        return 2
    outcome = agent.run(args.task, plan=args.plan)
    if args.json:  # headless mode for scripts and CI
        print(json.dumps(asdict(outcome), indent=1), file=sys.stdout, flush=True)
        return 0 if outcome.status in ("verified", "planned") else 1
    return report(outcome)


def cmd_research(args) -> int:
    """Answer a question from the web (and this folder), with numbered citations: read-only."""
    if args.json:
        PROGRESS["stream"] = sys.stderr
    cfg = load_config(args.config)
    args.repo, args.web = os.path.abspath(args.repo), True
    try:
        agent = build_agent(cfg, args, Session.create(args.repo, args.question))
    except (ProviderError, RuntimeError, KeyError) as exc:
        _out(f"error: {exc}")
        return 2
    out = agent.run(f"/research {args.question}", plan=True)
    if args.json:
        print(json.dumps(asdict(out), indent=1), flush=True)
    else:
        _out("\n" + (out.summary or f"(no answer: {out.stop_reason})"))
        for i, src in enumerate(out.sources, 1):
            _out(f"  [{i}] {src['title'] or src['url']} - {src['url']}")
    return 0 if out.status == "planned" else 1


def new_project(dest: Path) -> Path:
    """An empty folder with git, ready to build in (a website, an app, a library)."""
    dest = dest.expanduser().resolve()
    if dest.exists() and any(dest.iterdir()):
        raise RuntimeError(f"{dest} exists and is not empty")
    dest.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "GIT_AUTHOR_NAME": "broucode", "GIT_AUTHOR_EMAIL": "broucode@example.invalid",
           "GIT_COMMITTER_NAME": "broucode", "GIT_COMMITTER_EMAIL": "broucode@example.invalid"}
    for cmd in (["git", "init", "-q"], ["git", "commit", "-q", "--allow-empty", "-m", "Start project"]):
        subprocess.run(cmd, cwd=dest, check=True, env=env, capture_output=True)
    return dest


def cmd_new(args) -> int:
    try:
        dest = new_project(Path(args.folder))
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        _out(f"error: {exc}")
        return 2
    _out(f"new project at {dest} (git initialised). Next:\n  cd {dest}\n  broucode ui        "
         f"(then: \"Build a one-page portfolio site with ...\")")
    return 0


def cmd_review(args) -> int:
    """Review this branch's changes, or a GitHub pull request, read-only."""
    from .review import ReviewError, change_to_review, review_request, short_label
    if args.json:
        PROGRESS["stream"] = sys.stderr
    cfg = load_config(args.config)
    args.repo = os.path.abspath(args.repo)
    try:
        label, diff = change_to_review(args.repo, args.base, args.pr)
        task = review_request(label, diff)
        agent = build_agent(cfg, args, Session.create(args.repo, short_label(label, diff)))
    except (ReviewError, ProviderError, RuntimeError, KeyError) as exc:
        _out(f"error: {exc}")
        return 2
    _out(f"[review] {label}")
    agent.session.data["review_diff"] = diff
    outcome = agent.run(task, plan=True)
    review = outcome.summary or f"(no review: {outcome.stop_reason})"
    if args.post and args.pr and outcome.status == "planned":
        r = subprocess.run(["gh", "pr", "comment", str(args.pr), "--body-file", "-"], cwd=args.repo, text=True, capture_output=True,
                           input=f"{review}\n\n_Reviewed by BrouCode with {agent.provider.model}, an open model running locally._")
        _out(f"[review] posted to pull request #{args.pr}" if r.returncode == 0 else f"[review] could not post: {r.stderr.strip()[:300]}")
    if args.json:
        print(json.dumps({"reviewed": label, "status": outcome.status, "stop_reason": outcome.stop_reason, "review": review,
                          "counters": outcome.counters}, indent=1))
    else:
        _out("\n" + "=" * 70 + f"\nREVIEW of {label}\n" + "=" * 70 + f"\n{review}")
    return 0 if outcome.status == "planned" else 1


def cmd_plugin(args) -> int:
    from .plugins import PluginError, install, installed, remove
    try:
        if args.action == "add":
            p = install(args.source)
            _out(f"installed {p['name']} {p['version']}: {len(p['skills'])} skills, {len(p['commands'])} commands, "
                 f"{len(p['connectors'])} connectors. Plugins run on your computer: install only ones you trust.")
        elif args.action == "remove":
            remove(args.source)
            _out(f"removed {args.source}")
        else:
            for p in installed() or []:
                _out(f"{p['name']:<20} {p['version']:<8} skills: {', '.join(p['skills']) or '-'} | commands: "
                     f"{', '.join(p['commands']) or '-'} | connectors: {', '.join(p['connectors']) or '-'}")
            if not installed():
                _out("no plugins installed. Add one: broucode plugin add <folder or git URL>")
        return 0
    except PluginError as exc:
        _out(f"error: {exc}")
        return 2


def cmd_connector(args) -> int:
    import getpass
    from .oauth import OAuthError, login_cli
    from .plugins import CATALOG, PluginError, add_connector, add_from_catalog, all_connectors, remove_connector
    from .vault import set_secret
    try:
        if args.action == "add" and args.name in CATALOG and not (args.command or args.url):
            item = CATALOG[args.name]
            secrets = {k: getpass.getpass(f"{k} ({item.get('help', 'secret')}; not shown): ") for k in item.get("secrets", [])}
            add_from_catalog(args.name, secrets)
            _out(f"added {item['title']}." + (f" Sign in with: broucode connector login {args.name}" if item.get("auth") == "oauth"
                                              else " Check it with: broucode doctor"))
        elif args.action == "add":
            headers = dict(h.split(":", 1) for h in (args.header or []) if ":" in h)
            add_connector(args.name, args.command, args.allow or [], url=args.url,
                          headers={k.strip(): v.strip() for k, v in headers.items()}, auth="oauth" if args.oauth else None)
            _out(f"added {args.name}. Check it with: broucode doctor")
        elif args.action == "catalog":
            for key, item in CATALOG.items():
                how = "sign in" if item.get("auth") == "oauth" else ("needs " + ", ".join(item["secrets"])) if item.get("secrets") else "no key"
                _out(f"{key:<20} {item['title']:<20} {how:<26} {item['what']}")
        elif args.action == "secret":
            if not args.command:
                _out("usage: broucode connector secret NAME KEY   (the value is asked for, never put on the command line)")
                return 2
            set_secret(args.name, args.command[0], getpass.getpass(f"{args.command[0]} for {args.name} (not shown): "))
            _out(f"saved {args.command[0]} for {args.name} in your BrouCode home (not in any repository)")
        elif args.action == "login":
            spec = all_connectors(load_config(args.config)).get(args.name)
            if not spec or not spec.get("url"):
                _out(f"{args.name} is not a remote connector; add it with --url first")
                return 2
            login_cli(args.name, spec["url"], args.client_id)
            _out(f"signed in to {args.name}")
        elif args.action == "remove":
            remove_connector(args.name)
            _out(f"removed {args.name}")
        else:
            for name, spec in all_connectors(load_config(args.config)).items():
                _out(f"{name:<20} [{spec['source']}] {spec.get('url') or ' '.join(spec.get('command') or [])}")
        return 0
    except (PluginError, OAuthError) as exc:
        _out(f"error: {exc}")
        return 2


def cmd_build(args) -> int:
    """Project mode: plan milestones, then build and verify them one at a time."""
    from .project import run_project
    cfg = load_config(args.config)
    args.repo = os.path.abspath(args.repo)
    try:
        agent = build_agent(cfg, args, Session.create(args.repo, args.spec))
    except (ProviderError, RuntimeError, KeyError) as exc:
        _out(f"error: {exc}")
        return 2
    result = run_project(agent, args.spec, emit=_out, limit=args.max_milestones)
    _out("\n" + "=" * 70)
    for i, (m, status) in enumerate(result["results"], 1):
        _out(f"  {'OK ' if status in ('verified', 'no_change') else 'XX '} {i}. {m}  [{status}]")
    _out(f"BUILD: {result.get('completed', 0)}/{len(result['milestones'])} milestones verified"
         f" (progress file: {agent.session.dir / 'PLAN.md'})")
    from .workspace import session_diff
    _out(session_diff(agent.ws, agent.session.data["originals"]).rstrip() or "(no changes)")
    return 0 if result["status"] == "verified" else 1


def cmd_skills(args) -> int:
    for s in load_skills(os.path.abspath(args.repo)).values():
        _out(f"/{s.name:<20} [{s.source}] {s.description}")
    return 0


def cmd_resume(args) -> int:
    cfg = load_config(args.config)
    args.repo = os.path.abspath(args.repo)
    session = Session.load(args.session) if args.session else Session.latest_for(args.repo)
    if session is None:
        _out("no session to resume for this repository")
        return 2
    if session.data["status"] in ("verified",):
        _out(f"session {session.id} already completed")
        return 0
    args.repo = session.data["repo_root"]
    try:
        agent = build_agent(cfg, args, session)
    except (ProviderError, RuntimeError, KeyError) as exc:
        _out(f"error: {exc}")
        return 2
    return report(agent.resume())


def cmd_sessions(args) -> int:
    for p in sorted(sessions_dir().glob("*/state.json"))[-20:]:
        d = json.loads(p.read_text(encoding="utf-8"))
        _out(f"{d['id']}  {d['status']:<16} {d['repo_root']}  {d['task'][:50]!r}")
    return 0


def cmd_fixture(args) -> int:
    src = FIXTURES_DIR / args.name
    if not (src / "tests").is_dir():
        _out(f"unknown fixture '{args.name}'. Available: {', '.join(sorted(p.name for p in FIXTURES_DIR.iterdir() if (p / 'tests').is_dir()))}")
        return 2
    dest = Path(args.dest).resolve()
    if dest.exists() and any(dest.iterdir()):
        _out(f"{dest} exists and is not empty")
        return 2
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"), dirs_exist_ok=True)
    git_init(dest)
    _out(f"fixture '{args.name}' created at {dest} (git initialised, one commit)")
    return 0


def git_init(dest: Path) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "broucode", "GIT_AUTHOR_EMAIL": "broucode@example.invalid",
           "GIT_COMMITTER_NAME": "broucode", "GIT_COMMITTER_EMAIL": "broucode@example.invalid"}
    for cmd in (["git", "init", "-q"], ["git", "config", "core.autocrlf", "false"], ["git", "add", "-A"],
                ["git", "commit", "-q", "-m", "fixture"]):
        subprocess.run(cmd, cwd=dest, check=True, env=env, capture_output=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="broucode", description="Terminal coding assistant using open models.")
    ap.add_argument("--config", help="config file (default: ~/.broucode/config.toml)")
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--repo", default=".", help="repository root (default: current directory)")
        p.add_argument("--profile", help="inference profile from config (local, llamacpp, remote, ...)")
        p.add_argument("--allow-remote", action="store_true", help="confirm sending repository content to a non-local endpoint")
        p.add_argument("--runner", choices=["auto", "podman", "docker", "local"], help="test runner isolation")
        p.add_argument("--test-cmd", help="override test command, e.g. \"python -m pytest -q\"")
        p.add_argument("--yes", "-y", action="store_true", help="auto-approve proposed edits")
        p.add_argument("--max-calls", type=int, help="model call budget")
        p.add_argument("--web", action="store_true", help="allow web search and reading web pages (your search engine sees the queries)")

    p = sub.add_parser("chat", help="interactive session (the default when no command is given)")
    common(p)
    p.set_defaults(fn=cmd_chat)

    p = sub.add_parser("run", help="run a task")
    p.add_argument("task")
    common(p)
    p.add_argument("--plan", action="store_true", help="plan mode: read-only investigation, ends with a plan")
    p.add_argument("--json", action="store_true", help="print the outcome as JSON (headless / CI)")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("build", help="project mode: plan milestones, then build and verify them one by one")
    p.add_argument("spec", help="what to build, e.g. \"a photo-sharing backend with users, posts, follows and a feed\"")
    common(p)
    p.add_argument("--max-milestones", type=int, default=12)
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("research", help="answer a question from the web with numbered sources (read-only)")
    p.add_argument("question")
    common(p)
    p.add_argument("--json", action="store_true", help="print the answer and sources as JSON")
    p.set_defaults(fn=cmd_research)

    p = sub.add_parser("new", help="start a new project: an empty folder with git, ready for `broucode ui`")
    p.add_argument("folder")
    p.set_defaults(fn=cmd_new)

    p = sub.add_parser("review", help="review this branch's changes (or a GitHub pull request) read-only")
    common(p)
    p.add_argument("--base", help="branch to compare with (default: origin's default branch, main or master)")
    p.add_argument("--pr", type=int, help="review this GitHub pull request (needs the gh CLI, logged in)")
    p.add_argument("--post", action="store_true", help="with --pr: post the review as a comment on the pull request")
    p.add_argument("--json", action="store_true", help="print the review as JSON")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("plugin", help="install, list or remove plugins (Claude Code plugin folders work)")
    p.add_argument("action", choices=["add", "list", "remove"])
    p.add_argument("source", nargs="?", default="", help="add: a folder or git URL; remove: the plugin's name")
    p.set_defaults(fn=cmd_plugin)

    p = sub.add_parser("connector", help="connectors (MCP servers): catalog, add, secret, login, list, remove")
    p.add_argument("action", choices=["add", "list", "remove", "catalog", "secret", "login"])
    p.add_argument("name", nargs="?", default="")
    p.add_argument("command", nargs="*", help="add: the command that starts the server (put it after --); secret: the key's name")
    p.add_argument("--allow", action="append", help="a tool that may run without asking (repeatable)")
    p.add_argument("--url", help="add: a remote (Streamable HTTP) MCP server")
    p.add_argument("--header", action="append", help='add --url: e.g. "Authorization: Bearer ${MY_TOKEN}" (then: connector secret NAME MY_TOKEN)')
    p.add_argument("--oauth", action="store_true", help="add --url: the server uses OAuth sign-in (then: connector login NAME)")
    p.add_argument("--client-id", help="login: a client id you registered, for servers without dynamic registration")
    p.set_defaults(fn=cmd_connector)

    p = sub.add_parser("skills", help="list available skills (built-in, ~/.broucode/skills, plugins, repo .broucode/skills)")
    p.add_argument("--repo", default=".")
    p.set_defaults(fn=cmd_skills)

    p = sub.add_parser("resume", help="resume the latest (or given) session for --repo")
    p.add_argument("session", nargs="?")
    common(p)
    p.set_defaults(fn=cmd_resume)

    p = sub.add_parser("doctor", help="check endpoint, model, a structured tool call and a real edit")
    common(p)
    p.set_defaults(fn=lambda a: __import__("broucode.doctor", fromlist=["x"]).cmd_doctor(a))

    p = sub.add_parser("ui", help="local web UI: run tasks, review diffs, approve, see tests")
    common(p)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="do not open a browser tab")
    p.set_defaults(fn=lambda a: __import__("broucode.webui", fromlist=["x"]).cmd_ui(a))

    p = sub.add_parser("sessions", help="list recent sessions")
    p.set_defaults(fn=cmd_sessions)

    p = sub.add_parser("fixture", help="create a fixture repository (e.g. 'shop')")
    p.add_argument("name")
    p.add_argument("dest")
    p.set_defaults(fn=cmd_fixture)

    p = sub.add_parser("bench", help="run the benchmark harness")
    p.add_argument("--profile")
    p.add_argument("--allow-remote", action="store_true")
    p.add_argument("--suite", default="handwritten", choices=["handwritten", "generated", "all"],
                   help="handwritten (13 tasks), generated (1000+ bug-fix tasks from bench/generate.py), or all")
    p.add_argument("--split", default="all", choices=["tune", "heldout", "all"])
    p.add_argument("--tier", choices=["small", "large", "hard"], help="generated suite: only this tier")
    p.add_argument("--sample", type=int, help="stratified random sample of N tasks (same count per split/tier)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--workers", type=int, default=1, help="parallel runs (use with GPU/hosted endpoints)")
    p.add_argument("--quiet", action="store_true", help="print progress every 50 runs instead of every run")
    p.add_argument("--tasks", help="comma-separated task ids")
    p.add_argument("--variant", default="baseline")
    p.add_argument("--trials", type=int, default=1)
    p.add_argument("--out", default="bench/results")
    p.add_argument("--server-pid", type=int, help="PID of local inference server, for peak-memory sampling")
    p.set_defaults(fn=lambda a: __import__("broucode.bench", fromlist=["x"]).cmd_bench(a))

    argv = list(sys.argv[1:] if argv is None else argv)
    args = ap.parse_args(argv)
    if args.cmd is None:  # plain `broucode` (optionally with --config) opens the interactive session
        args = ap.parse_args(argv + ["chat"])
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
