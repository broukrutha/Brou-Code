"""The real HTTP adapter and `broucode doctor`, against a fake OpenAI-compatible server (no model)."""
import json
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from broucode.cli import main
from broucode.providers import OpenAICompatProvider, ProviderError


class FakeServer:
    def __init__(self, replies, model="fake-model", native=False, refuse=(), errors=(), models=None):
        self.replies, self.model, self.native, self.requests, self.refuse = list(replies), model, native, [], set(refuse)
        self.errors, self.models = list(errors), models or [model]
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
                self._send(200, {"data": [{"id": m} for m in outer.models]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                if outer.errors:   # e.g. 429 rate limit, answered with Retry-After: 0
                    self.send_response(outer.errors.pop(0))
                    self.send_header("Retry-After", "0")
                    self.end_headers()
                    return
                bad = set(body) & outer.refuse
                if bad:   # like a strict API that rejects fields it does not know
                    return self._send(400, {"error": {"message": f"Unknown name {sorted(bad)[0]!r}: Cannot find field."}})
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


def _sse_server(chunks, content_type="text/event-stream"):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            H.body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.end_headers()
            for c in chunks:
                self.wfile.write((c if isinstance(c, bytes) else f"data: {json.dumps(c)}\n\n".encode()))
                self.wfile.flush()
    httpd = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, H


def test_streaming_reply_reaches_the_watcher_and_parses_like_a_normal_one():
    reply = '{"tool": "read_file", "args": {"path": "a.py"}}'
    chunks = [{"model": "m", "choices": [{"delta": {"content": reply[i:i + 9]}}]} for i in range(0, len(reply), 9)]
    chunks += [{"choices": [{"delta": {}, "finish_reason": "stop"}]}, {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 12}}, b"data: [DONE]\n\n"]
    httpd, H = _sse_server(chunks)
    try:
        p = OpenAICompatProvider(f"http://127.0.0.1:{httpd.server_port}/v1", "m")
        seen = []
        p.on_text = seen.append
        r = p.complete([{"role": "user", "content": "hi"}])
        assert H.body["stream"] is True and seen[0] == "" and seen[-1] == reply and len(seen) > 3   # grew piece by piece
        assert r.tool_call.name == "read_file" and r.tool_call.args == {"path": "a.py"} and (r.prompt_tokens, r.completion_tokens) == (50, 12)
    finally:
        httpd.shutdown()


def test_streamed_native_tool_call_fragments_are_joined():
    frags = ['{"pa', 'th": "x', '.py"}']
    chunks = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c9", "function": {"name": "read_file", "arguments": ""}}]}}]}]
    chunks += [{"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": f}}]}}]} for f in frags]
    chunks += [{"choices": [{"delta": {}, "finish_reason": "tool_calls"}]}, b"data: [DONE]\n\n"]
    httpd, _ = _sse_server(chunks)
    try:
        p = OpenAICompatProvider(f"http://127.0.0.1:{httpd.server_port}/v1", "m", tool_mode="native")
        p.on_text = lambda t: None
        r = p.complete([{"role": "user", "content": "hi"}])
        assert r.tool_call.name == "read_file" and r.tool_call.args == {"path": "x.py"} and r.tool_call.id == "c9" and r.tokens_estimated
    finally:
        httpd.shutdown()


def test_server_that_ignores_stream_still_works():
    body = {"model": "m", "choices": [{"message": {"content": '{"tool": "finish", "args": {"summary": "ok"}}'}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}
    httpd, _ = _sse_server([json.dumps(body).encode()], content_type="application/json")
    try:
        p = OpenAICompatProvider(f"http://127.0.0.1:{httpd.server_port}/v1", "m")
        p.on_text = lambda t: None
        assert p.complete([{"role": "user", "content": "hi"}]).tool_call.name == "finish"
    finally:
        httpd.shutdown()


def test_a_cut_off_stream_is_asked_again_without_streaming():
    class H(BaseHTTPRequestHandler):
        bodies = []

        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            H.bodies.append(body)
            self.send_response(200)
            if body.get("stream"):   # llama.cpp cancelled this one mid-reply: no finish_reason
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.write(b'data: {"choices": [{"delta": {"content": "{\\"tool\\": \\"fin"}}]}\n\ndata: [DONE]\n\n')
                return
            data = json.dumps({"choices": [{"message": {"content": '{"tool": "finish", "args": {"summary": "ok"}}'}}]}).encode()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)
    httpd = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        p = OpenAICompatProvider(f"http://127.0.0.1:{httpd.server_port}/v1", "m")
        seen = []
        p.on_text = seen.append
        r = p.complete([{"role": "user", "content": "hi"}])
        assert r.tool_call.name == "finish" and [b.get("stream", False) for b in H.bodies] == [True, False] and seen[-1] == ""
    finally:
        httpd.shutdown()


def test_doctor_reports_a_missing_container_runtime_instead_of_crashing(server_factory, tmp_path, capsys, monkeypatch):
    import shutil
    srv = server_factory(['{"tool": "search_text", "args": {"pattern": "def greet"}}'])
    cfg = _write_cfg(tmp_path, srv.url)
    Path(cfg).write_text(Path(cfg).read_text().replace('mode = "local"', 'mode = "podman"'))   # the example config's default
    real = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name in ("podman", "docker") else real(name, *a, **k))
    assert main(["--config", cfg, "doctor"]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] test runner" in out and "podman is not installed" in out and "--runner local" in out


def test_strict_server_gets_a_plain_retry_and_no_optional_fields_after(server_factory):
    srv = server_factory(['{"tool": "list_files", "args": {}}'] * 2, refuse=("seed", "stream_options"))
    p = OpenAICompatProvider(srv.url, "fake-model")
    p.on_text = lambda t: None                      # the web app is watching: it would stream
    assert p.complete([{"role": "user", "content": "hi"}]).tool_call.name == "list_files"
    assert p.complete([{"role": "user", "content": "again"}]).tool_call.name == "list_files"
    assert [sorted({"seed", "stream", "stream_options"} & set(r)) for r in srv.requests] == [
        ["seed", "stream", "stream_options"], [], []]   # refused once, retried plainly, and never sent again
    with pytest.raises(ProviderError, match="HTTP 400"):  # other 400s still surface
        OpenAICompatProvider(server_factory([], refuse=("model",)).url, "fake-model").complete([{"role": "user", "content": "x"}])


def test_rate_limit_is_retried_then_reported(server_factory):
    srv = server_factory(['{"tool": "list_files", "args": {}}'], errors=[429, 503])
    assert OpenAICompatProvider(srv.url, "fake-model").complete([{"role": "user", "content": "hi"}]).tool_call.name == "list_files"
    assert len(srv.requests) == 3
    srv = server_factory([], errors=[429] * 5)
    with pytest.raises(ProviderError, match="HTTP 429"):
        OpenAICompatProvider(srv.url, "fake-model").complete([{"role": "user", "content": "hi"}])
    assert len(srv.requests) == 4                       # 1 + 3 retries, then the error surfaces


def test_doctor_matches_gemini_style_names_and_lists_close_ones(server_factory, tmp_path, capsys):
    gem = ["models/gemini-9-flash", "models/gemini-9-pro", "models/embedding-001"]
    srv = server_factory(['{"tool": "search_text", "args": {"pattern": "def greet"}}'], models=gem)
    assert main(["--config", _write_cfg(tmp_path, srv.url, model="gemini-9-flsh"), "doctor"]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] model identity" in out and "available: gemini-9-flash, gemini-9-pro" in out and "embedding" not in out.split("available:")[1]
    main(["--config", _write_cfg(tmp_path, srv.url, model="gemini-9-flash"), "doctor"])
    assert "[PASS] model identity" in capsys.readouterr().out


def test_a_reply_cut_off_at_max_tokens_is_reported_as_such(server_factory):
    # the real 4B model wrote 1023 of 1024 tokens of a new server.py; the half-written block surfaced as a parse error
    srv = server_factory([])
    srv.replies = ['{"tool": "propose_patch", "args": {"path": "app/server.py", "create": true}}\n<<<<<<< SEARCH\n=======\nimport json\ndef handler(']
    original = srv.httpd.RequestHandlerClass._send

    def cut_send(self, code, obj):
        if isinstance(obj, dict) and obj.get("choices"):
            obj["choices"][0]["finish_reason"] = "length"
        original(self, code, obj)
    srv.httpd.RequestHandlerClass._send = cut_send
    r = OpenAICompatProvider(srv.url, "fake-model", max_tokens=64).complete([{"role": "user", "content": "hi"}])
    assert r.tool_call is None and "cut off at the length limit (64 tokens)" in r.parse_error and "append" in r.parse_error


def test_local_models_get_a_longer_timeout_and_reply_budget():
    from broucode.providers import provider_from_profile
    local = provider_from_profile({"name": "l", "base_url": "http://127.0.0.1:11434/v1", "model": "m"})
    remote = provider_from_profile({"name": "r", "base_url": "https://api.example.com/v1", "model": "m"}, allow_remote=True)
    assert (local.timeout_s, remote.timeout_s, local.max_tokens) == (900, 300, 2048)
    assert provider_from_profile({"name": "x", "base_url": "http://127.0.0.1:1/v1", "model": "m", "timeout_s": 42}).timeout_s == 42


def test_built_in_local_profiles_use_the_slow_model_limits(tmp_path):
    # the defaults above never reached real users: the built-in profiles hard-coded 1024 tokens and 300 s
    from broucode.config import load_config, resolve_profile
    from broucode.providers import provider_from_profile
    cfg = tmp_path / "c.toml"
    cfg.write_text('default_profile = "local"\n[profiles.local]\nmodel = "qwen3:4b-instruct-2507-q4_K_M"\n')   # like a user's config
    for name in ("local", "llamacpp"):
        p = provider_from_profile(resolve_profile(load_config(str(cfg)), name))
        assert (p.max_tokens, p.timeout_s) == (2048, 900), name
