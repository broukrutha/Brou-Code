"""Remote (Streamable HTTP) MCP connectors, token secrets, and OAuth 2.1 sign-in against a fake server."""
import base64
import hashlib
import json
import os
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from broucode import oauth, vault
from broucode.mcp import MCPError, MCPHttpServer, connect
from broucode.plugins import CATALOG, PluginError, add_connector, add_from_catalog, all_connectors, connector_status


class Fake:
    """An MCP server behind OAuth: PRM (RFC 9728), AS metadata (RFC 8414), DCR (RFC 7591), PKCE, refresh."""

    def __init__(self, sse=True, expires_in=3600):
        self.sse, self.expires_in = sse, expires_in
        self.tokens, self.codes, self.clients, self.seen = set(), {}, {}, []
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, code, doc, headers=None):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(json.dumps(doc).encode())

            def do_GET(self):
                path, _, query = self.path.partition("?")
                if path == "/.well-known/oauth-protected-resource/mcp":
                    return self._json(200, {"resource": fake.base + "/mcp", "authorization_servers": [fake.base + "/as"],
                                            "scopes_supported": ["read"]})
                if path == "/.well-known/oauth-authorization-server/as":
                    return self._json(200, {"issuer": fake.base + "/as", "authorization_endpoint": fake.base + "/as/authorize",
                                            "token_endpoint": fake.base + "/as/token", "registration_endpoint": fake.base + "/as/register",
                                            "code_challenge_methods_supported": ["S256"]})
                if path == "/as/authorize":   # the user approves at once; the fake remembers the PKCE challenge
                    q = dict(urllib.parse.parse_qsl(query))
                    assert q["code_challenge_method"] == "S256" and q["client_id"] in fake.clients and q["resource"] == fake.base + "/mcp"
                    code = f"code{len(fake.codes)}"
                    fake.codes[code] = q
                    self.send_response(302)
                    self.send_header("Location", f"{q['redirect_uri']}?code={code}&state={q['state']}")
                    self.end_headers()
                    return
                self._json(404, {})

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path == "/as/register":
                    doc = json.loads(body)
                    cid = f"client{len(fake.clients)}"
                    fake.clients[cid] = doc
                    return self._json(201, {"client_id": cid, **doc})
                if self.path == "/as/token":
                    f = dict(urllib.parse.parse_qsl(body.decode()))
                    if f["grant_type"] == "authorization_code":
                        q = fake.codes.pop(f["code"], None)
                        want = base64.urlsafe_b64encode(hashlib.sha256(f["code_verifier"].encode()).digest()).rstrip(b"=").decode()
                        if not q or q["code_challenge"] != want or q["redirect_uri"] != f["redirect_uri"]:
                            return self._json(400, {"error": "invalid_grant"})
                    elif f.get("refresh_token") != "refresh-1":
                        return self._json(400, {"error": "invalid_grant"})
                    tok = f"tok{len(fake.tokens) + 1}"
                    fake.tokens.add(tok)
                    return self._json(200, {"access_token": tok, "token_type": "Bearer", "expires_in": fake.expires_in,
                                            "refresh_token": "refresh-1"})
                if self.path == "/mcp":
                    auth = self.headers.get("Authorization", "")
                    fake.seen.append((auth, self.headers.get("Mcp-Session-Id"), self.headers.get("X-Team")))
                    if auth.removeprefix("Bearer ") not in fake.tokens:
                        return self._json(401, {"error": "unauthorized"}, {
                            "WWW-Authenticate": f'Bearer resource_metadata="{fake.base}/.well-known/oauth-protected-resource/mcp"'})
                    msg = json.loads(body)
                    if "id" not in msg:
                        self.send_response(202)
                        self.end_headers()
                        return
                    result = {"initialize": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}},
                              "tools/list": {"tools": [{"name": "whoami", "inputSchema": {"type": "object", "properties": {}}}]},
                              "tools/call": {"content": [{"type": "text", "text": f"you are {auth[-4:]}"}]}}.get(msg["method"])
                    reply = {"jsonrpc": "2.0", "id": msg["id"], "result": result}
                    if fake.sse and msg["method"] == "tools/call":
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.end_headers()
                        note = {"jsonrpc": "2.0", "method": "notifications/progress", "params": {}}
                        self.wfile.write(f"data: {json.dumps(note)}\n\nevent: message\ndata: {json.dumps(reply)}\n\n".encode())
                        return
                    return self._json(200, reply, {"Mcp-Session-Id": "s-1"})
                self._json(404, {})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def fake():
    f = Fake()
    yield f
    f.srv.shutdown()


def browser(auth_url: str) -> str:
    """Follow the authorize redirect like a browser would; return the callback URL it lands on."""
    import urllib.request

    class Stop(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            raise urllib.error.HTTPError(newurl, code, msg, headers, fp)
    try:
        urllib.request.build_opener(Stop()).open(auth_url, timeout=5)
    except urllib.error.HTTPError as exc:
        return exc.headers["Location"]
    raise AssertionError("no redirect")


def test_oauth_discovery_registration_pkce_and_refresh(fake):
    meta = oauth.discover(fake.base + "/mcp")
    assert meta["token_endpoint"] == fake.base + "/as/token" and meta["resource"] == fake.base + "/mcp"
    url = oauth.begin("acme", fake.base + "/mcp", "http://127.0.0.1:9/cb")
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert q["code_challenge_method"] == "S256" and q["scope"] == "read" and q["client_id"] == "client0"
    assert fake.clients["client0"]["token_endpoint_auth_method"] == "none"            # a public client, as OAuth 2.1 wants
    landing = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(browser(url)).query))
    with pytest.raises(oauth.OAuthError, match="unknown or expired"):
        oauth.complete("forged-state", landing["code"])
    assert oauth.complete(landing["state"], landing["code"]) == "acme"
    assert oauth.access_token("acme") == "tok1" and oauth.signed_in("acme")
    with pytest.raises(oauth.OAuthError, match="unknown or expired"):                  # a state works once
        oauth.complete(landing["state"], landing["code"])
    secrets = vault.load()["acme"]
    vault.set_many("acme", {"oauth_expires_at": str(int(time.time()) - 5)})          # expired: refreshed on use
    assert oauth.access_token("acme") == "tok2"
    assert oauth.begin("acme", fake.base + "/mcp", "http://127.0.0.1:9/cb") and len(fake.clients) == 1   # registration reused
    if os.name != "nt":
        assert oct((vault._file()).stat().st_mode & 0o777) == "0o600"
    assert secrets["oauth_refresh_token"] == "refresh-1"


def test_http_mcp_with_oauth_token_and_sse(fake):
    with pytest.raises(MCPError, match="not signed in"):
        connect("acme", {"url": fake.base + "/mcp", "auth": "oauth"}, ".")
    landing = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(browser(oauth.begin("acme", fake.base + "/mcp", "http://127.0.0.1:9/cb"))).query))
    oauth.complete(landing["state"], landing["code"])
    srv = connect("acme", {"url": fake.base + "/mcp", "auth": "oauth", "headers": {"X-Team": "core"}}, ".")
    assert isinstance(srv, MCPHttpServer) and [t["name"] for t in srv.tools] == ["whoami"]
    assert srv.call_tool("whoami", {}) == (False, "you are tok1")                     # answered over an SSE stream
    assert fake.seen[-1] == ("Bearer tok1", "s-1", "core")                             # session id and headers carried
    with pytest.raises(MCPError, match="sign in or set its token"):
        MCPHttpServer("anon", fake.base + "/mcp")


def test_token_header_filled_from_secrets_never_from_the_file(fake, monkeypatch):
    fake.tokens.add("pat-123")
    add_connector("tracker", url=fake.base + "/mcp", headers={"Authorization": "Bearer ${TRACKER_TOKEN}"})
    spec = all_connectors({})["tracker"]
    assert "pat-123" not in json.dumps(spec)
    monkeypatch.delenv("TRACKER_TOKEN", raising=False)
    with pytest.raises(MCPError, match="needs TRACKER_TOKEN"):
        connect("tracker", spec, ".")
    assert connector_status("tracker", spec)["secrets"] == [{"name": "TRACKER_TOKEN", "set": False}]
    vault.set_secret("tracker", "TRACKER_TOKEN", "pat-123")
    assert connect("tracker", spec, ".").call_tool("whoami", {}) == (False, "you are -123")
    st = connector_status("tracker", spec)
    assert st["auth"] == "token" and st["secrets"] == [{"name": "TRACKER_TOKEN", "set": True}] and "pat-123" not in json.dumps(st)


def test_catalog_and_url_rules():
    assert {"github", "notion", "playwright", "context7"} <= set(CATALOG)
    with pytest.raises(PluginError, match="needs GITHUB_TOKEN"):
        add_from_catalog("github", {})
    add_from_catalog("github", {"GITHUB_TOKEN": "ghp_x", "OTHER": "ignored"})
    assert all_connectors({})["github"]["url"].startswith("https://") and vault.load()["github"] == {"GITHUB_TOKEN": "ghp_x"}
    add_from_catalog("notion")
    assert connector_status("notion", all_connectors({})["notion"]) | {"where": ""} == {
        "name": "notion", "source": "you", "kind": "remote", "where": "", "auth": "oauth", "secrets": [], "signed_in": False}
    with pytest.raises(PluginError, match="use https"):
        add_connector("plain", url="http://tracker.example.com/mcp")
    with pytest.raises(PluginError, match="no catalog connector"):
        add_from_catalog("nope")
    from broucode.plugins import remove_connector
    remove_connector("github")
    assert "github" not in vault.load()                                                 # its token goes with it


def test_plugin_http_servers_are_loaded(tmp_path):
    from broucode.plugins import install, plugin_connectors
    src = tmp_path / "p"
    (src / ".claude-plugin").mkdir(parents=True)
    (src / ".claude-plugin" / "plugin.json").write_text('{"name": "remote-tools"}')
    (src / ".mcp.json").write_text(json.dumps({"mcpServers": {
        "docs": {"type": "http", "url": "https://docs.example.com/mcp", "headers": {"Authorization": "Bearer ${DOCS_KEY}"}},
        "old": {"type": "sse", "url": "https://old.example.com/sse"}}}))
    install(str(src))
    conns = plugin_connectors()
    assert conns["docs"]["url"] == "https://docs.example.com/mcp" and "old" not in conns
