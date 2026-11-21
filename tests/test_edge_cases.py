"""Edge cases at the trust boundaries: files from Windows editors, odd web pages, broken servers, malformed requests.

Each test pins down behaviour that once broke (or would break) for a real user; the comment says what it was.
"""
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from broucode import oauth, vault, web
from broucode.mcp import MCPError, MCPHttpServer
from broucode.providers import OpenAICompatProvider, ProviderError
from broucode.workspace import MAX_FILE_BYTES, PatchError, PathError, Workspace
from tests.conftest import git_init


def serve(handler_methods: dict):
    """A local server whose do_GET / do_POST are the given functions (self) -> None."""
    H = type("H", (BaseHTTPRequestHandler,), {"log_message": lambda *a: None, **handler_methods})
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def reply(self, code, body, ctype="application/json", headers=None):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    self.send_response(code)
    self.send_header("Content-Type", ctype)
    for k, v in (headers or {}).items():
        self.send_header(k, v)
    self.end_headers()
    self.wfile.write(data)


# ================================================================ files from real editors
def test_utf8_bom_python_file_can_be_edited_and_keeps_its_bom(tmp_path):
    # Notepad saves UTF-8 with a BOM; the syntax check used to reject every edit to such a file
    (tmp_path / "app.py").write_bytes("\ufeffname = 'é'\nprint(name)\n".encode("utf-8"))
    ws = Workspace(tmp_path)
    p = ws.build_patch("p1", "app.py", [{"old": "name = 'é'", "new": "name = 'ü'"}], False)
    ws.apply_patch(p)
    assert (tmp_path / "app.py").read_bytes() == "\ufeffname = 'ü'\nprint(name)\n".encode("utf-8")
    with pytest.raises(PatchError, match="SyntaxError"):   # a real syntax error is still caught
        ws.build_patch("p2", "app.py", [{"old": "print(name)", "new": "print(name"}], False)


def test_unicode_file_names_and_content(tmp_path):
    (tmp_path / "données").mkdir()
    (tmp_path / "données" / "日本.py").write_text("x = '日本'\n", encoding="utf-8")
    ws = Workspace(tmp_path)
    assert ws.read_lines("données/日本.py", 1, None).text == "1| x = '日本'"
    ws.apply_patch(ws.build_patch("p1", "données/日本.py", [{"old": "'日本'", "new": "'東京'"}], False))
    assert "東京" in (tmp_path / "données" / "日本.py").read_text(encoding="utf-8")
    assert ws.search("東京") == ["données/日本.py:1: x = '東京'"]


def test_folder_without_git_lists_source_files_only(tmp_path):
    for f in ("src/a.py", "node_modules/pkg/index.js", "__pycache__/a.pyc", ".venv/lib/x.py", "README.md"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x\n")
    ws = Workspace(tmp_path)
    assert sorted(ws.list_files()) == ["README.md", "src/a.py"]
    assert ws.git_status() == ["(not a git repository)"]


def test_reads_that_must_fail_clearly(tmp_path):
    (tmp_path / "blob.bin").write_bytes(b"\x00\x01PNG")
    (tmp_path / "dir").mkdir()
    (tmp_path / "big.txt").write_bytes(b"a\n" * (MAX_FILE_BYTES // 2 + 1))
    ws = Workspace(tmp_path)
    for path, msg in [("blob.bin", "binary"), ("dir", "not a file"), ("missing.py", "not a file"), ("big.txt", "too large"),
                      ("../outside.txt", "escapes"), ("/etc/passwd", "absolute"), ("C:\\Windows\\win.ini", "absolute"),
                      ("~/.ssh/id_rsa", "absolute"), ("a\x00b", "non-empty string"), ("   ", "non-empty string")]:
        with pytest.raises(PathError, match=msg):
            ws.read_lines(path, 1, None)


def test_search_with_an_invalid_regex_searches_the_literal_text(tmp_path):
    (tmp_path / "m.py").write_text("total = f(a, (b\n")
    assert Workspace(tmp_path).search("f(a, (b") == ["m.py:1: total = f(a, (b"]   # "(" alone is not a valid regex


def test_patch_shape_errors(tmp_path):
    (tmp_path / "m.py").write_text("a = 1\n")
    ws = Workspace(tmp_path)
    with pytest.raises(PatchError, match="does not exist"):
        ws.build_patch("p", "new.py", [{"old": "x", "new": "y"}], False)
    with pytest.raises(PatchError, match="exactly one edit"):
        ws.build_patch("p", "new.py", [{"old": "", "new": "a"}, {"old": "", "new": "b"}], True)
    with pytest.raises(PatchError, match="both 'old' and 'new' are empty"):
        ws.build_patch("p", "m.py", [{"old": "", "new": ""}], False)


# ================================================================ web pages as they really are
def test_page_charsets(monkeypatch):
    # windows-1252 is still common; it used to come out as "Caf\ufffd"
    pages = {"https://a.example/": ("text/html; charset=windows-1252", "<title>Café</title><p>naïve</p>".encode("cp1252")),
             "https://b.example/": ("text/html; charset=no-such-charset", "<title>ok é</title>".encode("utf-8")),
             "https://c.example/": ("text/html", "<title>Ünïcode</title>".encode("utf-8")),
             "https://d.example/": ("image/png", b"\x89PNG..."),
             "https://e.example/": ("application/json", b'{"a": 1}')}
    monkeypatch.setattr(web, "http_get", lambda url, **k: pages[url])
    assert web.fetch("https://a.example/")["title"] == "Café"
    assert web.fetch("https://b.example/")["title"] == "ok é"
    assert web.fetch("https://c.example/")["title"] == "Ünïcode"
    assert web.fetch("https://e.example/")["text"] == '{"a": 1}'
    with pytest.raises(web.WebError, match="image/png"):
        web.fetch("https://d.example/")


def test_html_to_text_survives_broken_markup():
    title, text = web.html_to_text("<title>T &amp; Co</title><p>one<p>two<script>bad()<div>still script</script>"
                                   "<style>x{}</style><p>three &lt;tag&gt;<nav><a>menu</a></nav><p>four")
    assert title == "T & Co"
    assert text.split("\n") == ["one", "two", "three <tag>", "four"]
    assert web.html_to_text("") == ("", "") and web.html_to_text("<<<>>>") == ("", "<<<>>>")


def test_a_redirect_cannot_reach_a_private_address(monkeypatch):
    def do_GET(self):
        reply(self, 302, b"", headers={"Location": f"http://127.0.0.1:{self.server.server_port}/admin"})
    srv, base = serve({"do_GET": do_GET})
    monkeypatch.setattr(web, "_public", lambda host: host == "localhost")   # pretend "localhost" is a public site
    try:
        with pytest.raises(web.WebError, match="local or private"):
            web.fetch(base.replace("127.0.0.1", "localhost") + "/go")
    finally:
        srv.shutdown()


def test_site_check_link_forms(tmp_path):
    for f in ("my page.html", "css/site.css", "img/a b.png", "docs/index.html"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("")
    (tmp_path / "index.html").write_text(
        '<a href="my%20page.html">encoded</a><link rel=stylesheet href="css/site.css?v=3#x"><img src="/img/a%20b.png">'
        '<a href="docs/">dir</a><a href="docs">dir, no slash</a><a href="#top">anchor</a><a href="?q=1">query only</a>'
        '<a href="mailto:x@y.z">m</a><a href="tel:1">t</a><img src="data:image/png;base64,AA"><a href="javascript:void(0)">j</a>'
        '<a href="//cdn.example.com/x.js">cdn</a><a href="https://example.com/">ext</a>')
    assert web.site_check(str(tmp_path), ["index.html"]) == (True, "site check passed: 1 page(s); every local link and asset exists")
    (tmp_path / "index.html").write_text('<a href="../outside.html">up</a><script src="app.js"></script>')
    ok, msg = web.site_check(str(tmp_path), ["index.html"])
    assert not ok and "../outside.html not found" in msg and "app.js not found" in msg


# ================================================================ model servers that misbehave
def test_model_server_answering_with_a_web_page_is_a_clear_error():
    # a wrong base_url or a proxy's error page used to crash the turn with a JSONDecodeError
    srv, base = serve({"do_POST": lambda self: reply(self, 200, b"<html>Sign in to the Wi-Fi</html>", "text/html")})
    try:
        with pytest.raises(ProviderError, match="did not answer with JSON.*Wi-Fi"):
            OpenAICompatProvider(base + "/v1", "m").complete([{"role": "user", "content": "x"}])
    finally:
        srv.shutdown()


def test_retry_after_as_a_date_falls_back_to_backoff(monkeypatch):
    calls = {"n": 0}

    def do_POST(self):
        calls["n"] += 1
        if calls["n"] == 1:
            return reply(self, 429, {"error": "slow down"}, headers={"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"})
        reply(self, 200, {"choices": [{"message": {"content": '{"tool": "list_files", "args": {}}'}}]})
    srv, base = serve({"do_POST": do_POST})
    slept = []
    import broucode.providers as P
    monkeypatch.setattr(P.time, "sleep", slept.append)
    try:
        assert OpenAICompatProvider(base + "/v1", "m").complete([{"role": "user", "content": "x"}]).tool_call.name == "list_files"
    finally:
        srv.shutdown()
    assert slept == [4.0]


def test_empty_or_odd_completions_are_errors_not_crashes():
    answers = iter([{"choices": []}, {"choices": [{}]}, {"no": "choices"}, [1, 2]])
    srv, base = serve({"do_POST": lambda self: reply(self, 200, next(answers))})
    try:
        p = OpenAICompatProvider(base + "/v1", "m")
        for _ in range(4):
            with pytest.raises(ProviderError, match="malformed"):
                p.complete([{"role": "user", "content": "x"}])
    finally:
        srv.shutdown()


# ================================================================ remote MCP servers that misbehave
@pytest.mark.parametrize("answer, msg", [
    (lambda self: reply(self, 200, b"<html>oops</html>", "text/html"), "did not answer with JSON"),
    (lambda self: reply(self, 500, {"error": "boom"}), "HTTP 500"),
    (lambda self: reply(self, 200, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32600, "message": "bad request"}}), "initialize failed: bad request"),
    (lambda self: reply(self, 200, {"jsonrpc": "2.0", "id": 99, "result": {}}), "sent no answer"),
    (lambda self: reply(self, 200, b"data: not json\n\n", "text/event-stream"), "sent no answer"),
])
def test_remote_mcp_server_failures_are_mcp_errors(answer, msg):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        answer(self)
    srv, base = serve({"do_POST": do_POST})
    try:
        with pytest.raises(MCPError, match=msg):
            MCPHttpServer("x", base + "/mcp", timeout_s=5)
    finally:
        srv.shutdown()
    with pytest.raises(MCPError, match="not reachable"):
        MCPHttpServer("x", "http://127.0.0.1:9/mcp", timeout_s=2)


# ================================================================ OAuth servers of every shape
class AuthServer:
    """Configurable authorization server: with or without resource metadata, registration and S256."""

    def __init__(self, prm=True, register=True, s256=True, token_ok=True):
        self.cfg = dict(prm=prm, register=register, s256=s256, token_ok=token_ok)
        me = self

        def do_GET(h):
            path = h.path.split("?")[0]
            if path == "/mcp":
                return reply(h, 405, {})
            if path.startswith("/.well-known/oauth-protected-resource") and me.cfg["prm"]:
                return reply(h, 200, {"resource": me.base + "/mcp", "authorization_servers": [me.base]})
            if path == "/.well-known/oauth-authorization-server":
                meta = {"authorization_endpoint": me.base + "/authorize", "token_endpoint": me.base + "/token",
                        "code_challenge_methods_supported": ["S256"] if me.cfg["s256"] else ["plain"]}
                if me.cfg["register"]:
                    meta["registration_endpoint"] = me.base + "/register"
                return reply(h, 200, meta)
            if path == "/authorize":   # approve at once and redirect back, like a signed-in user
                q = dict(urllib.parse.parse_qsl(h.path.split("?", 1)[1]))
                h.send_response(302)
                h.send_header("Location", f"{q['redirect_uri']}?code=ok&state={q['state']}")
                return h.end_headers()
            reply(h, 404, {})

        def do_POST(h):
            body = h.rfile.read(int(h.headers.get("Content-Length") or 0))
            if h.path == "/mcp":
                return reply(h, 401, {}, headers={"WWW-Authenticate": "Bearer"})
            if h.path == "/register":
                return reply(h, 201, {"client_id": "dyn-1"})
            if h.path == "/token":
                form = dict(urllib.parse.parse_qsl(body.decode()))
                if not me.cfg["token_ok"] or form.get("grant_type") == "refresh_token":
                    return reply(h, 400, {"error": "invalid_grant", "error_description": "no"})
                return reply(h, 200, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600})
            reply(h, 404, {})
        self.srv, self.base = serve({"do_GET": do_GET, "do_POST": do_POST})


def test_oauth_discovery_without_resource_metadata_uses_the_servers_origin():
    a = AuthServer(prm=False)
    try:
        meta = oauth.discover(a.base + "/mcp")
        assert meta["token_endpoint"] == a.base + "/token" and meta["resource"] == a.base + "/mcp"
    finally:
        a.srv.shutdown()


def test_oauth_refuses_servers_without_pkce_and_needs_a_client_id_without_registration():
    a = AuthServer(s256=False)
    try:
        with pytest.raises(oauth.OAuthError, match="PKCE S256"):
            oauth.begin("x", a.base + "/mcp", "http://127.0.0.1:9/cb")
        a.cfg.update(s256=True, register=False)
        with pytest.raises(oauth.OAuthError, match="--client-id"):
            oauth.begin("x", a.base + "/mcp", "http://127.0.0.1:9/cb")
        url = oauth.begin("x", a.base + "/mcp", "http://127.0.0.1:9/cb", client_id="mine")
        assert "client_id=mine" in url
    finally:
        a.srv.shutdown()


def test_oauth_token_and_refresh_failures():
    a = AuthServer(token_ok=False)
    try:
        url = oauth.begin("x", a.base + "/mcp", "http://127.0.0.1:9/cb")
        state = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))["state"]
        with pytest.raises(oauth.OAuthError, match="token exchange failed.*no"):
            oauth.complete(state, "ok")
        assert not oauth.signed_in("x")
        vault.set_many("x", {"oauth_access_token": "old", "oauth_refresh_token": "RT", "oauth_token_endpoint": a.base + "/token",
                             "oauth_expires_at": str(int(time.time()) - 10)})
        assert oauth.access_token("x") is None            # refresh refused: signed out, not a crash
    finally:
        a.srv.shutdown()


def test_terminal_sign_in_receives_the_browser_redirect():
    a = AuthServer()
    try:
        def browser(url):   # follow the authorize redirect to BrouCode's loopback, like a real browser tab
            import urllib.request
            threading.Thread(target=lambda: urllib.request.urlopen(url, timeout=5).read(), daemon=True).start()
        assert oauth.login_cli("acme", a.base + "/mcp", open_browser=browser, timeout_s=10) == "acme"
        assert oauth.access_token("acme") == "AT"
    finally:
        a.srv.shutdown()


# ================================================================ the web app under malformed requests
@pytest.fixture
def app(tmp_path):
    from types import SimpleNamespace
    from broucode.config import load_config
    from broucode.webui import make_server
    repo = tmp_path / "r"
    repo.mkdir()
    (repo / "a.txt").write_text("a\n")
    git_init(repo)
    cfg = tmp_path / "c.toml"
    cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = []\n[runner]\nmode = "local"\n')
    args = SimpleNamespace(config=str(cfg), repo=str(repo), profile=None, allow_remote=False, runner=None, test_cmd=None,
                           yes=False, max_calls=None)
    server = make_server(load_config(str(cfg)), args)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def raw(server, method, path, body=b"", headers=None):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    h = {"Host": f"127.0.0.1:{server.server_port}", "X-BrouCode-Token": server.app.token, "Content-Length": str(len(body)),
         **(headers or {})}
    c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    for k, v in h.items():
        c.putheader(k, v)
    c.endheaders()
    if body:
        c.send(body)
    r = c.getresponse()
    data = r.read()
    return r.status, json.loads(data) if r.getheader("Content-Type", "").startswith("application/json") else data


@pytest.mark.parametrize("method, path, body, headers, code", [
    ("GET", "/api/state?since=abc", b"", {}, 200),           # used to drop the connection (int("abc"))
    ("GET", "/api/state?since=-5", b"", {}, 200),
    ("POST", "/api/new", b"{}", {"Content-Length": "abc"}, 400),
    ("POST", "/api/new", b"{}", {"Content-Length": "999999999"}, 413),
    ("POST", "/api/send", b'{"a": "\xff\xfe"}', {}, 400),    # invalid UTF-8
    ("POST", "/api/send", b"[1, 2]", {}, 400),
    ("POST", "/api/send", b'{"text": 5}', {}, 400),          # used to crash: int has no strip()
    ("POST", "/api/send", b'{"text": "x", "repo": 5}', {}, 400),
    ("POST", "/api/send", b'{"text": "   "}', {}, 400),
    ("POST", "/api/review", b'{"pr": "abc"}', {}, 400),
    ("POST", "/api/approve", b'{"id": "x", "decision": "yes"}', {}, 409),
    ("POST", "/api/undo", b'{"turn": "x"}', {}, 409),
    ("POST", "/api/nope", b"{}", {}, 404),
])
def test_malformed_requests_get_clear_answers(app, method, path, body, headers, code):
    status, out = raw(app, method, path, body, headers)
    assert status == code, out
    if code >= 400:
        assert isinstance(out, dict) and out.get("error")
    assert raw(app, "GET", "/api/health")[0] == 200            # and the app keeps serving


def test_friendly_messages_and_unexpected_errors(app, monkeypatch):
    assert raw(app, "POST", "/api/review", b'{"pr": "abc"}')[1]["error"].startswith("The pull request must be a number")

    def broken(body):
        raise RuntimeError("disk on fire")
    monkeypatch.setattr(app.app, "new", broken)
    status, out = raw(app, "POST", "/api/new", b"{}")
    assert status == 500 and "disk on fire" in out["error"]      # the page shows why instead of "lost contact"
    assert raw(app, "GET", "/api/health")[0] == 200


def test_requests_without_token_or_from_other_hosts_are_refused(app):
    assert raw(app, "POST", "/api/new", b"{}", {"X-BrouCode-Token": "wrong"})[0] == 403
    assert raw(app, "POST", "/api/new", b"{}", {"X-BrouCode-Token": ""})[0] == 403
    for host in ("evil.example", "127.0.0.1.evil.example", "localhost.evil.example:80", ""):
        assert raw(app, "GET", "/", headers={"Host": host})[0] == 403, host
        assert raw(app, "POST", "/api/new", b"{}", {"Host": host})[0] == 403, host
    assert raw(app, "GET", "/", headers={"Host": "localhost:1"})[0] == 200


# ================================================================ research turns when the web misbehaves
def test_research_turn_survives_empty_results_and_unreadable_pages(shop, monkeypatch):
    from tests.test_web import agent_for
    monkeypatch.setattr(web, "search", lambda q, cfg=None, n=6: [] if "nothing" in q else
                        [{"title": "Docs", "url": "https://docs.example/a", "snippet": "s"}])
    monkeypatch.setattr(web, "fetch", lambda url, **k: (_ for _ in ()).throw(web.WebError("https://docs.example/a answered HTTP 503")))
    script = [{"tool": "web_search", "args": {"query": "nothing here"}}, {"tool": "web_search", "args": {"query": "docs"}},
              {"tool": "web_fetch", "args": {"url": "https://docs.example/a"}},
              {"tool": "finish", "args": {"summary": "Could not confirm: the docs page was down [1]."}}]
    agent = agent_for(shop, script, {})
    out = agent.run("/research is it documented?", plan=True)
    msgs = "\n".join(m["content"] or "" for m in agent.session.data["messages"])
    assert out.status == "planned" and "No results. Try different words." in msgs and "ERROR: https://docs.example/a answered HTTP 503" in msgs
    assert out.sources == [{"url": "https://docs.example/a", "title": "Docs"}]


def test_a_second_divider_in_a_block_is_named_not_reported_as_a_syntax_error(tmp_path):
    # the real 4B model wrote: SEARCH (empty) / ======= / a draft / ======= / the final file; twice, without learning why
    from broucode.providers import parse_edit_blocks
    reply = "<<<<<<< SEARCH\n=======\nclass A:\n    pass\n=======\nclass A:\n    x = 1\n>>>>>>> REPLACE\n"
    blocks = parse_edit_blocks(reply)
    with pytest.raises(PatchError, match="line '=======' at line 3: a SEARCH/REPLACE block has exactly one ======= line"):
        Workspace(tmp_path).build_patch("p1", "m.py", blocks, True)


def test_a_plan_written_as_prose_with_braces_is_accepted(shop):
    # the real 4B model's plan said "PUT /todos/{id}"; the braces made it "invalid JSON" three times, and the build died
    from tests.test_agent_integration import make_agent
    plan = ("1. Create the store and its tests in app/store.py and tests/test_store.py.\n"
            "2. Add the JSON API in app/server.py: GET /todos, POST /todos, PUT /todos/{id}, DELETE /todos/{id}.\n"
            "3. Add web/index.html, web/app.js and web/style.css that call the API.\n"
            "4. Add a Dockerfile, docker-compose.yml and .github/workflows/ci.yml running the tests.")
    out = make_agent(shop, [plan]).run("plan a to-do app", plan=True)
    assert out.status == "planned" and out.summary == plan
    out = make_agent(shop, ['{"tool": "search_text", "args": {"pattern": ' + "x" * 220]).run("plan", plan=True)
    assert out.counters["format_errors"] == 1 and out.summary == "script exhausted"   # a broken tool call ("{...") is still an error


def test_creating_a_file_tolerates_a_blank_line_left_in_search(tmp_path):
    # the real 4B model wrote "<<<<<<< SEARCH\n\n=======" for a new file three times and was stopped for repeating itself
    from broucode.providers import parse_edit_blocks
    blocks = parse_edit_blocks("<<<<<<< SEARCH\n\n=======\nclass Todo:\n    pass\n>>>>>>> REPLACE\n")
    assert blocks[0]["old"].strip() == ""
    ws = Workspace(tmp_path)
    ws.apply_patch(ws.build_patch("p1", "app/store.py", blocks, True))
    assert (tmp_path / "app" / "store.py").read_text() == "class Todo:\n    pass\n"
    with pytest.raises(PatchError, match="exactly one edit"):        # real old text on a new file is still refused
        ws.build_patch("p2", "app/other.py", [{"old": "x = 1", "new": "y"}], True)
