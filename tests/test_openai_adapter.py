"""The real HTTP adapter and `codeagent doctor`, against a fake OpenAI-compatible server (no model)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from codeagent.cli import main
from codeagent.providers import OpenAICompatProvider, ProviderError


class FakeServer:
    def __init__(self, replies, model="fake-model", native=False):
        self.replies, self.model, self.native, self.requests = list(replies), model, native, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._send(200, {"data": [{"id": outer.model}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                if not outer.replies:
                    return self._send(500, {"error": "no more replies"})
                r = outer.replies.pop(0)
                msg = {"role": "assistant", "content": r if isinstance(r, str) else ""}
                if not isinstance(r, str):
                    msg["tool_calls"] = [{"id": "c1", "type": "function",
                                          "function": {"name": r["tool"], "arguments": json.dumps(r["args"])}}]
                self._send(200, {"model": outer.model, "choices": [{"message": msg}],
                                 "usage": {"prompt_tokens": 100, "completion_tokens": 10}})

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def server_factory():
    servers = []

    def make(*a, **k):
        s = FakeServer(*a, **k)
        servers.append(s)
        return s
    yield make
    for s in servers:
        s.close()


def test_json_mode_request_and_parse(server_factory):
    srv = server_factory(['{"tool": "list_files", "args": {}}'])
    p = OpenAICompatProvider(srv.url, "fake-model")
    r = p.complete([{"role": "user", "content": "hi"}])
    assert r.tool_call.name == "list_files" and r.prompt_tokens == 100 and not r.tokens_estimated
    assert srv.requests[0]["response_format"] == {"type": "json_object"} and srv.requests[0]["temperature"] == 0.0
    assert "tools" not in srv.requests[0]
    assert p.list_models() == ["fake-model"]


def test_native_mode(server_factory):
    srv = server_factory([{"tool": "read_file", "args": {"path": "a.py"}}])
    p = OpenAICompatProvider(srv.url, "fake-model", tool_mode="native")
    r = p.complete([{"role": "user", "content": "hi"}])
    assert r.tool_call.name == "read_file" and r.tool_call.args == {"path": "a.py"}
    assert {t["function"]["name"] for t in srv.requests[0]["tools"]} >= {"propose_patch", "run_tests"}


def test_http_error_is_provider_error(server_factory):
    srv = server_factory([])
    with pytest.raises(ProviderError, match="HTTP 500"):
        OpenAICompatProvider(srv.url, "fake-model").complete([{"role": "user", "content": "hi"}])


def _write_cfg(tmp_path, url, model="fake-model"):
    cfg = tmp_path / "config.toml"
    cfg.write_text(f'default_profile = "t"\n[profiles.t]\nkind = "openai"\nbase_url = "{url}"\nmodel = "{model}"\n'
                   '[runner]\nmode = "local"\n')
    return str(cfg)


def test_doctor_passes_with_a_capable_model(server_factory, tmp_path, capsys):
    srv = server_factory([
        '{"tool": "search_text", "args": {"pattern": "def greet"}}',                       # structured tool call check
        '{"tool": "read_file", "args": {"path": "greet.py"}}',                             # edit on fixture
        '{"tool": "propose_patch", "args": {"path": "greet.py", "edits": [{"old": "\\"Hello,\\" + name", "new": "\\"Hello, \\" + name"}]}}',
        '{"tool": "run_tests", "args": {}}',
        '{"tool": "finish", "args": {"summary": "fixed"}}',
    ])
    rc = main(["--config", _write_cfg(tmp_path, srv.url), "doctor"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "[PASS] edit on fixture" in out and "LOCAL" in out


def test_doctor_distinguishes_loads_but_cannot_edit(server_factory, tmp_path, capsys):
    srv = server_factory(['{"tool": "search_text", "args": {"pattern": "greet"}}', '{"tool": "read_file", "args": {"path": "greet.py"}}']
                         + ['{"tool": "propose_patch", "args": {"path": "greet.py", "edits": [{"old": "nope", "new": "x"}]}}'] * 2
                         + ["not json at all"] * 6)
    rc = main(["--config", _write_cfg(tmp_path, srv.url), "doctor"])
    out = capsys.readouterr().out
    assert rc == 1 and "[PASS] structured tool call" in out and "[FAIL] edit on fixture" in out
    assert "NOT valid edits" in out


def test_doctor_reports_missing_model_and_unreachable(server_factory, tmp_path, capsys):
    srv = server_factory([], model="other-model")
    assert main(["--config", _write_cfg(tmp_path, srv.url), "doctor"]) == 1
    assert "[FAIL] model identity" in capsys.readouterr().out
    assert main(["--config", _write_cfg(tmp_path, "http://127.0.0.1:9/v1"), "doctor"]) == 1
    assert "[FAIL] connectivity" in capsys.readouterr().out


def test_run_refuses_remote_without_opt_in(tmp_path, capsys, shop):
    rc = main(["--config", _write_cfg(tmp_path, "https://gpu.example.com/v1"), "run", "x", "--repo", str(shop)])
    assert rc == 2 and "--allow-remote" in capsys.readouterr().out
