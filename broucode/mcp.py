"""Minimal MCP client: stdio transport, newline-delimited JSON-RPC 2.0, tools only.

Servers come from the user's own config file (never from the repository), run on this machine outside the
test sandbox, and every call the user has not allow-listed is approved first, like run_command.
"""
from __future__ import annotations

import atexit
import os
import collections
import json
import queue
import shutil
import subprocess
import threading
import time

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


_RUNNING: dict[tuple, MCPServer] = {}


def start_servers(servers: dict, cwd: str, ui=print) -> dict[str, MCPServer]:
    """Start (or reuse) the configured servers. A server that fails to start is reported and skipped."""
    out = {}
    for name, spec in (servers or {}).items():
        spec = spec if isinstance(spec, dict) else {}
        key = (name, json.dumps(spec, sort_keys=True), str(cwd))
        srv = _RUNNING.get(key)
        if srv is None or srv.proc.poll() is not None:
            try:
                srv = MCPServer(name, spec.get("command") or [], str(cwd), spec.get("allow_tools", ()),
                                spec.get("timeout_s", 30), spec.get("env"))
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
