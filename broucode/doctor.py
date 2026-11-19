"""`broucode doctor`: prove the configured model can actually do the job, step by step.

Distinguishes: endpoint unreachable / model missing / model answers but cannot emit a valid
tool call / model emits tool calls but cannot produce a valid, test-passing edit.
Never switches profiles on failure.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .agent import Agent, Budgets, Options
from .cli import _out, git_init
from .config import load_config, resolve_profile, resolve_runner_mode
from .providers import OpenAICompatProvider, ProviderError, provider_from_profile
from .runner import Runner
from .session import Session
from .mcp import start_servers
from .plugins import all_connectors
from .tools import ToolValidationError, prompt_tool_list, validate_call
from .workspace import Workspace

GREET = 'def greet(name):\n    """Return a friendly greeting."""\n    return "Hello," + name\n'
GREET_TEST = 'from greet import greet\n\n\ndef test_greet():\n    assert greet("Ada") == "Hello, Ada"\n'


def _row(ok: bool | None, name: str, detail: str) -> bool | None:
    mark = {True: "PASS", False: "FAIL", None: "SKIP"}[ok]
    _out(f"  [{mark}] {name:<22} {detail}")
    return ok


def cmd_doctor(args) -> int:
    cfg = load_config(args.config)
    _out(f"broucode doctor (config: {cfg['_path']})")
    try:
        profile = resolve_profile(cfg, args.profile)
        provider = provider_from_profile(profile, allow_remote=args.allow_remote)
    except (KeyError, ProviderError) as exc:
        _row(False, "profile", str(exc))
        return 2
    where = "LOCAL (stays on this machine)" if provider.is_local else "REMOTE (repository content leaves this machine)"
    _row(True, "profile", f"{profile['name']}: {provider.model} via {getattr(provider, 'base_url', '?')} - {where}")
    results = []

    # 1. connectivity + identity
    if isinstance(provider, OpenAICompatProvider):
        try:
            t0 = time.monotonic()
            models = provider.list_models()
            results.append(_row(True, "connectivity", f"/models answered in {time.monotonic() - t0:.2f}s"))
        except ProviderError as exc:
            _row(False, "connectivity", f"{exc}  (is Ollama/llama-server running? no fallback is attempted)")
            return 1
        names = [m.removeprefix("models/") for m in models]   # Gemini lists "models/gemini-..."
        want = provider.model.removeprefix("models/")
        found = want in names or any(m.split(":")[0] == want.split(":")[0] for m in names)
        results.append(_row(found, "model identity", f"configured '{provider.model}'; server reports {names[:5]}"
                            + (f" (+{len(names) - 5} more)" if len(names) > 5 else "")))
        if not found:
            words = [w for w in re.split(r"[-:._/]", want) if len(w) > 3]
            close = [m for m in names if any(w in m for w in words)] or names
            _out(f"     available: {', '.join(close[:30])}")
            _out(f"     hint: `ollama pull {provider.model}`, or fix `model` in {cfg['_path']}" if provider.is_local
                 else f"     hint: set `model` in {cfg['_path']} to one of the names above")
            return 1

    # 2. one structured tool call
    msgs = [{"role": "system", "content": "You control tools. Tools:\n" + prompt_tool_list()
             + ("" if provider.native_tools else '\nReply with exactly one JSON object: {"tool": "<name>", "args": {...}}')},
            {"role": "user", "content": "Find where the function `greet` is defined. Use the search tool."}]
    try:
        reply = provider.complete(msgs)
    except ProviderError as exc:
        _row(False, "tool call", str(exc))
        return 1
    err = reply.parse_error
    if reply.tool_call and not err:
        try:
            validate_call(reply.tool_call.name, reply.tool_call.args)
        except ToolValidationError as exc:
            err = str(exc)
    tc_ok = err is None and reply.tool_call is not None and reply.tool_call.name == "search_text"
    results.append(_row(tc_ok, "structured tool call",
                        f"{reply.tool_call.name if reply.tool_call else '-'} {reply.tool_call.args if reply.tool_call else ''} "
                        f"({reply.latency_s:.1f}s, {reply.completion_tokens} tok){'  error: ' + err if err else ''}"))
    if not tc_ok:
        _out("     the model loads and answers, but did not produce a valid tool call. Try tool_mode = \"json\" with "
             "json_response_format = true, or a larger model.")
        return 1

    # 3. runner
    try:
        mode = resolve_runner_mode(getattr(args, "runner", None) or cfg["runner"].get("mode", "auto"))
        if mode in ("podman", "docker") and not shutil.which(mode):
            results.append(_row(False, "test runner", f"{mode} is not installed: install it, or run tests without a sandbox "
                                                      f"with --runner local (or [runner] mode = \"local\" in your config)"))
        elif mode in ("podman", "docker"):
            img = cfg["runner"]["image"]
            ok = subprocess.run([shutil.which(mode), "image", "exists" if mode == "podman" else "inspect", img],
                                capture_output=True).returncode == 0
            results.append(_row(ok, "test runner", f"{mode}, image {img}{'' if ok else ' missing: podman build -t ' + img + ' runner/'}"))
        else:
            results.append(_row(True, "test runner", "local subprocess (NOT isolated; repository tests run as you)"))
    except RuntimeError as exc:
        results.append(_row(False, "test runner", str(exc)))
        mode = "local"

    # 3b. MCP servers from the user's config: they start and list tools
    for name, spec in all_connectors(cfg).items():
        msgs = []
        srv = start_servers({name: spec}, os.getcwd(), msgs.append).get(name)
        results.append(_row(srv is not None, f"mcp {name}", f"{len(srv.tools)} tools: {', '.join(t['name'] for t in srv.tools[:8])}"
                            if srv else (msgs[0] if msgs else "not started")))

    # 4. a real edit on a disposable fixture, verified by a test (always local runner: our own fixture)
    with tempfile.TemporaryDirectory(prefix="broucode-doctor-") as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        (repo / "greet.py").write_text(GREET)
        (repo / "test_greet.py").write_text(GREET_TEST)
        git_init(repo)
        ws = Workspace(repo)
        session = Session.create(str(repo), "doctor", base_dir=Path(tmp) / "sessions")
        agent = Agent(ws, provider, Runner(ws, ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "{target}"], timeout_s=60),
                      session, approver=lambda p: "yes", budgets=Budgets(max_model_calls=8, max_wall_s=600),
                      options=Options(edit_format=profile.get("edit_format", "json")), ui=lambda m: None)
        t0 = time.monotonic()
        out = agent.run("greet() is missing a space after the comma. Fix it and run the tests.")
        c = out.counters
        detail = (f"{out.status} in {time.monotonic() - t0:.0f}s, {c['model_calls']} calls, {c['format_errors']} invalid actions, "
                  f"{c['patch_errors']} invalid patches, {c['prompt_tokens'] + c['completion_tokens']} tokens")
        ok = out.status == "verified"
        results.append(_row(ok, "edit on fixture", detail))
        if not ok:
            if c["patches_applied"] == 0 and (c["patch_errors"] or c["format_errors"]):
                _out("     the model produces tool calls but NOT valid edits: it is not usable for patching as configured.")
            elif c["patches_applied"]:
                _out("     the model edited the file but the test did not pass.")
    return 0 if all(r is not False for r in results) else 1
