"""Minimal MCP client, tools only: stdio (newline-delimited JSON-RPC 2.0) and Streamable HTTP transports.

Servers come from the user's own config, plugins or connectors (never from the repository); stdio servers run on
this machine outside the test sandbox; every call the user has not allow-listed is approved first, like run_command.
Remote servers authenticate with a token header (`${NAME}` filled from your secrets) or OAuth (oauth.py).
"""
from __future__ import annotations

import atexit
import collections
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request

PROTOCOL_VERSION = "2025-06-18"


class MCPError(Exception):
    pass


class MCPServer:
    def __init__(self, name: str, command: list[str], cwd: str, allow_tools=(), timeout_s: float = 30, env: dict | None = None):
        if not command or not all(isinstance(a, str) for a in command):
            raise MCPError(f"[mcp.servers.{name}] command must be a list of strings")
        self.name, self.allow_tools, self.timeout_s = name, set(allow_tools), float(timeout_s)
        exe = shutil.which(command[0]) or command[0]  # Windows: finds npx.cmd / uvx.exe
        self.proc = subprocess.Popen([exe, *command[1:]], cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, env={**os.environ, **env} if env else None)
        self._lines: queue.Queue = queue.Queue()
        self._stderr: collections.deque = collections.deque(maxlen=5)  # shown when the server dies
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=lambda: self._stderr.extend(self.proc.stderr), daemon=True).start()
        self._id = 0
        self._handshake()

    def alive(self) -> bool:
        return self.proc.poll() is None

    def _handshake(self):
        try:
            self.request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                        "clientInfo": {"name": "broucode", "version": "0.1"}})
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            self.tools, cursor = [], None
            for _ in range(10):
                page = self.request("tools/list", {"cursor": cursor} if cursor else {})
                self.tools += [t for t in page.get("tools", []) if isinstance(t, dict) and isinstance(t.get("name"), str)]
                cursor = page.get("nextCursor")
                if not cursor:
                    break
        except Exception:
            self.close()
            raise

    def _read(self):
        for raw in self.proc.stdout:
            self._lines.put(raw)
        self._lines.put(None)

    def _send(self, msg: dict):
        try:
            self.proc.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
            self.proc.stdin.flush()
        except OSError as exc:
            raise MCPError(f"MCP server {self.name!r} is not running ({exc})") from None

    def request(self, method: str, params: dict) -> dict:
        self._id += 1
        rid = self._id
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        end = time.monotonic() + self.timeout_s
        while True:
            try:
                raw = self._lines.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty:
                raise MCPError(f"MCP server {self.name!r} did not answer {method} within {self.timeout_s:.0f}s") from None
            if raw is None:
                self.proc.wait(timeout=5)
                tail = b"".join(self._stderr).decode("utf-8", "replace").strip()[-400:]
                raise MCPError(f"MCP server {self.name!r} exited{': ' + tail if tail else ''}")
            try:
                msg = json.loads(raw)
            except ValueError:
                continue  # stray log line on stdout
            if not isinstance(msg, dict):
                continue
            if "method" in msg and "id" in msg:  # a request from the server (sampling, roots...): not supported
                self._send({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "not supported"}})
                continue
            if msg.get("id") != rid:
                continue  # notifications, progress
            if "error" in msg:
                err = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
                raise MCPError(f"{method} failed: {err.get('message', err)}")
            return msg.get("result") or {}

    def call_tool(self, tool: str, arguments: dict) -> tuple[bool, str]:
        """(is_error, text) with non-text content summarised."""
        r = self.request("tools/call", {"name": tool, "arguments": arguments})
        parts = []
        for item in r.get("content") or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text":
                parts.append(str(item.get("text", "")))
            elif item.get("type") == "resource" and isinstance(item.get("resource"), dict) and "text" in item["resource"]:
                parts.append(str(item["resource"]["text"]))
            else:
                parts.append(f"[{item.get('type', 'unknown')} content omitted]")
        if not parts and r.get("structuredContent") is not None:
            parts.append(json.dumps(r["structuredContent"]))
        return bool(r.get("isError")), "\n".join(parts)

    def close(self):
        if self.proc.poll() is None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                self.proc.kill()


class MCPHttpServer(MCPServer):
    """Streamable HTTP transport: every message is a POST to one URL; answers come back as JSON or as an SSE stream."""

    def __init__(self, name: str, url: str, headers: dict | None = None, allow_tools=(), timeout_s: float = 30, token=None):
        self.name, self.url, self.allow_tools, self.timeout_s = name, url, set(allow_tools), float(timeout_s)
        self.headers, self.token = dict(headers or {}), token   # token(): the current OAuth access token, or None
        self.session_id, self.protocol, self._id = None, None, 0
        self._handshake()
        self.protocol = PROTOCOL_VERSION

    def alive(self) -> bool:
        return True

    def _post(self, msg: dict):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **self.headers}
        if self.token and self.token():
            h["Authorization"] = f"Bearer {self.token()}"
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        if self.protocol:
            h["MCP-Protocol-Version"] = self.protocol
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(), headers=h, method="POST")
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout_s)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise MCPError(f"MCP server {self.name!r} refused the request (HTTP {exc.code}): sign in or set its token "
                               f"(broucode connector login {self.name} / broucode connector secret {self.name} NAME)") from None
            raise MCPError(f"MCP server {self.name!r} answered HTTP {exc.code}") from None
        except (urllib.error.URLError, OSError) as exc:
            raise MCPError(f"MCP server {self.name!r} is not reachable ({getattr(exc, 'reason', exc)})") from None
        self.session_id = resp.headers.get("Mcp-Session-Id") or self.session_id
        return resp

    def _send(self, msg: dict):
        self._post(msg).close()

    def request(self, method: str, params: dict) -> dict:
        self._id += 1
        rid = self._id
        with self._post({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}) as resp:
            if "text/event-stream" in resp.headers.get("Content-Type", ""):
                msgs = self._sse(resp)    # read inside the with: the stream may stay open after our answer
            else:
                body = resp.read()
                try:
                    msgs = [json.loads(body)] if body.strip() else []
                except ValueError:
                    raise MCPError(f"MCP server {self.name!r} did not answer with JSON: {body[:120]!r}") from None
            for msg in msgs:
                if isinstance(msg, dict) and msg.get("id") == rid:
                    if "error" in msg:
                        err = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
                        raise MCPError(f"{method} failed: {err.get('message', err)}")
                    return msg.get("result") or {}
        raise MCPError(f"MCP server {self.name!r} sent no answer to {method}")

    @staticmethod
    def _sse(resp):
        data = []
        for raw in resp:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
            elif not line and data:
                try:
                    msg = json.loads("\n".join(data))
                except ValueError:
                    msg = None
                data = []
                if msg is not None:
                    yield msg
        if data:
            try:
                yield json.loads("\n".join(data))
            except ValueError:
                pass

    def close(self):
        pass


_RUNNING: dict[tuple, MCPServer] = {}
_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def _fill(value, secrets: dict) -> str:
    """${NAME} from the connector's secrets, then your environment; a missing one is an error, not an empty header."""
    def sub(m):
        v = secrets.get(m.group(1)) or os.environ.get(m.group(1))
        if not v:
            raise MCPError(f"needs {m.group(1)}: broucode connector secret <name> {m.group(1)}")
        return v
    return _VAR.sub(sub, str(value))


def connect(name: str, spec: dict, cwd: str) -> MCPServer:
    from . import oauth, vault
    secrets = {k: v for k, v in vault.load().get(name, {}).items() if not k.startswith("oauth_")}
    allow, timeout = spec.get("allow_tools", ()), spec.get("timeout_s", 30)
    if spec.get("url"):
        token = (lambda: oauth.access_token(name)) if spec.get("auth") == "oauth" else None
        if token and not token():
            raise MCPError(f"not signed in: broucode connector login {name} (or Sign in in the web app)")
        headers = {k: _fill(v, secrets) for k, v in (spec.get("headers") or {}).items()}
        return MCPHttpServer(name, _fill(spec["url"], secrets), headers, allow, timeout, token)
    env = {**{k: _fill(v, secrets) for k, v in (spec.get("env") or {}).items()}, **secrets}
    return MCPServer(name, spec.get("command") or [], str(cwd), allow, timeout, env or None)


def start_servers(servers: dict, cwd: str, ui=print) -> dict[str, MCPServer]:
    """Start (or reuse) the configured servers. A server that fails to start is reported and skipped."""
    out = {}
    for name, spec in (servers or {}).items():
        spec = spec if isinstance(spec, dict) else {}
        key = (name, json.dumps(spec, sort_keys=True), str(cwd))
        srv = _RUNNING.get(key)
        if srv is None or not srv.alive():
            try:
                srv = connect(name, spec, str(cwd))
            except (MCPError, OSError) as exc:
                ui(f"[mcp] {name}: not started: {exc}")
                continue
            _RUNNING[key] = srv
        out[name] = srv
    if out:
        ui(f"[mcp] {', '.join(f'{n} ({len(s.tools)} tools)' for n, s in out.items())}")
    return out


def tools_prompt(servers: dict[str, MCPServer], limit: int = 40) -> str:
    lines = []
    for name, srv in servers.items():
        for t in srv.tools:
            props = (t.get("inputSchema") or {}).get("properties") or {}
            req = set((t.get("inputSchema") or {}).get("required") or [])
            sig = ", ".join(f"{k}{'' if k in req else '?'}" for k in props)
            lines.append(f"- {name} / {t['name']}({sig}): {' '.join(str(t.get('description', '')).split())[:160]}")
    if not lines:
        return ""
    more = f"\n(+{len(lines) - limit} more)" if len(lines) > limit else ""
    return ("\n\nMCP tools, called with mcp_call(server, tool, arguments). The user may have to approve each call:\n"
            + "\n".join(lines[:limit]) + more)


atexit.register(lambda: [s.close() for s in _RUNNING.values()])
