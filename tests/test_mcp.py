"""The MCP client against a real stdio server process (tests/fake_mcp_server.py)."""
import sys
from pathlib import Path

import pytest

from broucode.mcp import MCPError, MCPServer, start_servers
from tests.test_agent_integration import TASK, make_agent

FAKE = [sys.executable, str(Path(__file__).with_name("fake_mcp_server.py"))]


def test_client_handshake_pagination_and_calls(tmp_path):
    srv = MCPServer("fake", FAKE, str(tmp_path), timeout_s=10)
    try:
        assert [t["name"] for t in srv.tools] == ["echo", "write_note"]          # two pages via nextCursor
        assert srv.call_tool("echo", {"text": "hi"}) == (False, "echo: hi\n[image content omitted]")
        with pytest.raises(MCPError, match="no such method"):
            srv.request("resources/list", {})
    finally:
        srv.close()
    assert srv.proc.poll() is not None


def test_bad_server_is_reported_not_fatal(tmp_path):
    seen = []
    crash = [sys.executable, "-c", "import sys; sys.stderr.write('ModuleNotFoundError: boom'); sys.exit(1)"]
    assert start_servers({"broken": {"command": crash, "timeout_s": 5}}, str(tmp_path), seen.append) == {}
    assert "broken: not started" in seen[0] and "exited: ModuleNotFoundError: boom" in seen[0]   # the reason is shown


def test_agent_mcp_calls_need_approval_unless_allow_listed(shop):
    asked = []

    def approver(req):
        asked.append(req.command)
        return "yes" if "write_note" in req.command else "no"
    servers = start_servers({"notes": {"command": FAKE, "allow_tools": ["echo"]}}, str(shop), lambda m: None)
    script = [{"tool": "mcp_call", "args": {"server": "notes", "tool": "echo", "arguments": {"text": "hi"}}},   # allow-listed
              {"tool": "mcp_call", "args": {"server": "notes", "tool": "write_note", "arguments": {"text": "x"}}},  # approved
              {"tool": "mcp_call", "args": {"server": "notes", "tool": "nope"}},
              {"tool": "mcp_call", "args": {"server": "other", "tool": "echo"}},
              {"tool": "finish", "args": {"summary": "done"}}]
    agent = make_agent(shop, script, approver=approver)
    agent.mcp = servers
    agent.run(TASK)
    msgs = [m["content"] for m in agent.session.data["messages"]]
    assert "notes / echo(text): Echo the text back." in msgs[0] and "mcp_call(server" in msgs[0]
    out = [m for m in msgs if m.startswith('<tool_output name="mcp_call"')]
    assert "echo: hi" in out[0] and "written" in out[1] and "Files changed on disk" in out[1]
    assert "has no tool 'nope'" in out[2] and "no MCP server 'other'" in out[3]
    assert asked == ['mcp notes/write_note {"text": "x"}'] and (shop / "NOTE.txt").read_text() == "x"
    assert agent.session.data["stop_reason"].startswith("no reviewed edits; files were changed only by")


def test_mcp_tool_hidden_without_servers(shop):
    agent = make_agent(shop, [{"tool": "finish", "args": {"summary": "done"}}])
    agent.run(TASK)
    assert "mcp_call" not in agent.session.data["messages"][0]["content"]
