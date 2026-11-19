"""The web app as a general agent: research mode, website preview, new projects, connector catalog and sign-in."""
import http.client
import json
import threading
import urllib.parse
from types import SimpleNamespace

import pytest

from broucode import web
from broucode.config import load_config
from broucode.webui import make_server
from tests.test_connectors_auth import Fake, browser
from tests.test_web import serve
from tests.test_webui import call, wait_for


@pytest.fixture
def searx():
    routes = {}
    srv, base = serve(routes)
    routes["/search"] = ("application/json", json.dumps({"results": [
        {"title": "Release notes 3.2", "url": "https://docs.example.org/notes", "content": "3.2 adds zero-copy reads"}]}))
    yield base
    srv.shutdown()


@pytest.fixture
def app(tmp_path, shop, searx):
    script = [{"tool": "web_search", "args": {"query": "release 3.2 changes"}},
              {"tool": "finish", "args": {"summary": "3.2 adds zero-copy reads [1].\n\nSources:\n[1] Release notes 3.2 - https://docs.example.org/notes"}}]
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(f'default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = [{", ".join(repr(json.dumps(s)) for s in script)}]\n'
                        f'[runner]\nmode = "local"\n[web]\nsearxng_url = "{searx}"\n')
    args = SimpleNamespace(config=str(cfg_path), repo=str(shop), profile=None, allow_remote=False, runner=None,
                           test_cmd=None, yes=False, max_calls=None)
    server = make_server(load_config(str(cfg_path)), args)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def raw_get(server, path):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    conn.request("GET", path, headers={"Host": f"127.0.0.1:{server.server_port}"})
    r = conn.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def test_research_mode_answers_with_sources(app):
    code, _ = call(app, "POST", "/api/send", {"text": "What changed in release 3.2?", "mode": "research"})
    assert code == 200
    s = wait_for(app, lambda s: any(e["kind"] == "result" for e in s["events"]))
    user = next(e for e in s["events"] if e["kind"] == "user")
    assert user["text"] == "What changed in release 3.2?" and user["mode"] == "research"
    out = next(e for e in s["events"] if e["kind"] == "result")["outcome"]
    assert out["status"] == "planned" and out["sources"] == [{"url": "https://docs.example.org/notes", "title": "Release notes 3.2"}]
    assert any(e["kind"] == "web" and "release 3.2 changes" in e["text"] for e in s["events"])
    assert s["info"]["web"] == "searxng"


def test_preview_serves_the_project_sandboxed(app, shop):
    (shop / "site").mkdir()
    (shop / "site" / "index.html").write_text("<h1>Hello</h1>")
    (shop / ".env").write_text("SECRET=1")
    tok = app.app.preview_token
    code, headers, body = raw_get(app, f"/preview/{tok}/site/")
    assert code == 200 and body == b"<h1>Hello</h1>" and headers["Content-Type"].startswith("text/html")
    assert headers["Content-Security-Policy"].startswith("sandbox allow-scripts") and "allow-same-origin" not in headers["Content-Security-Policy"]
    for bad in (f"/preview/{tok}/.env", f"/preview/{tok}/.git/config", f"/preview/{tok}/../../etc/passwd",
                f"/preview/{tok}/%2e%2e/%2e%2e/etc/passwd", "/preview/wrong-token/site/index.html", f"/preview/{tok}/nope.html"):
        assert raw_get(app, bad)[0] == 404, bad
    assert tok != app.app.token and call(app, "GET", "/api/state?since=0")[1]["info"]["preview"] == tok


def test_new_project_folder(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    code, out = call(app, "POST", "/api/project", {"name": "portfolio site"})
    assert code == 200 and out["repo"].endswith("broucode-projects/portfolio site")
    assert (tmp_path / "me" / "broucode-projects" / "portfolio site" / ".git").is_dir()
    assert call(app, "POST", "/api/project", {"name": "../escape"})[0] == 400
    assert "not empty" in call(app, "POST", "/api/project", {"name": "portfolio site"})[1]["error"]   # never overwrites


def test_catalog_secrets_never_reach_the_page(app):
    code, out = call(app, "GET", "/api/plugins")
    gh = next(c for c in out["catalog"] if c["key"] == "github")
    assert gh["auth"] == "token" and gh["secrets"] == ["GITHUB_TOKEN"] and not gh["added"]
    assert call(app, "POST", "/api/connectors", {"action": "catalog", "name": "github"})[0] == 400       # token required
    code, out = call(app, "POST", "/api/connectors", {"action": "catalog", "name": "github", "secrets": {"GITHUB_TOKEN": "ghp_secret"}})
    assert code == 200 and "ghp_secret" not in json.dumps(out)
    st = next(c for c in out["connectors"] if c["name"] == "github")
    assert st["secrets"] == [{"name": "GITHUB_TOKEN", "set": True}] and st["kind"] == "remote"
    code, out = call(app, "POST", "/api/connectors", {"name": "tracker", "url": "https://tracker.example.com/mcp", "token_name": "TRACKER_TOKEN"})
    assert code == 200 and next(c for c in out["connectors"] if c["name"] == "tracker")["secrets"] == [{"name": "TRACKER_TOKEN", "set": False}]
    code, out = call(app, "POST", "/api/connectors", {"action": "secret", "name": "tracker", "secrets": {"TRACKER_TOKEN": "t0k"}})
    assert code == 200 and "t0k" not in json.dumps(out) and next(c for c in out["connectors"] if c["name"] == "tracker")["secrets"][0]["set"]


def test_oauth_sign_in_through_the_app():
    fake = Fake()
    try:
        import tempfile
        from pathlib import Path
        from tests.conftest import git_init
        repo = Path(tempfile.mkdtemp()) / "r"
        repo.mkdir()
        (repo / "a.txt").write_text("a")
        git_init(repo)
        cfg = Path(repo.parent / "c.toml")
        cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = []\n')
        args = SimpleNamespace(config=str(cfg), repo=str(repo), profile=None, allow_remote=False, runner=None, test_cmd=None,
                               yes=False, max_calls=None)
        server = make_server(load_config(str(cfg)), args)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        assert call(server, "POST", "/api/connectors", {"name": "acme", "url": fake.base + "/mcp", "oauth": True})[0] == 200
        code, out = call(server, "POST", "/api/connectors", {"action": "login", "name": "acme", "port": server.server_port})
        assert code == 200 and "code_challenge=" in out["auth_url"]
        landing = browser(out["auth_url"])
        assert landing.startswith(f"http://127.0.0.1:{server.server_port}/oauth/callback?")
        code, _, body = raw_get(server, landing[len(f"http://127.0.0.1:{server.server_port}"):])
        assert code == 200 and b"Signed in to acme" in body
        _, out = call(server, "GET", "/api/plugins")
        assert next(c for c in out["connectors"] if c["name"] == "acme")["signed_in"] is True
        code, out = call(server, "POST", "/api/connectors", {"action": "test", "name": "acme"})
        assert out["ok"] and out["tools"] == ["whoami"]
        code, _, body = raw_get(server, "/oauth/callback?state=forged&code=x")
        assert b"Sign-in failed" in body
        server.shutdown()
        server.server_close()
    finally:
        fake.srv.shutdown()
