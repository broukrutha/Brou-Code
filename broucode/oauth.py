"""OAuth 2.1 sign-in for remote (HTTP) MCP connectors, as the MCP authorization spec describes it.

  1. discovery: the server's 401 names its protected-resource metadata (RFC 9728), which names the
     authorization server, whose metadata (RFC 8414) gives the endpoints
  2. dynamic client registration (RFC 7591) when the server offers it, else a client id you give
  3. authorization code + PKCE (S256) in your browser, back to a loopback redirect on this machine
  4. token exchange with the resource indicator (RFC 8707); refresh tokens are used when the access token expires

Tokens are stored with the connector's other secrets (vault.py), never in a repository.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import vault


class OAuthError(Exception):
    pass


PENDING: dict[str, dict] = {}   # state -> sign-in in progress (only in this process)


def _req(url: str, data: dict | None = None, form: bool = False, headers: dict | None = None) -> tuple[int, dict, dict]:
    body = None
    h = {"Accept": "application/json", **(headers or {})}
    if data is not None:
        body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=h), timeout=20) as r:
            raw, code, hdrs = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as exc:
        raw, code, hdrs = exc.read(), exc.code, dict(exc.headers or {})
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise OAuthError(f"could not reach {url}: {getattr(exc, 'reason', exc)}") from None
    try:
        doc = json.loads(raw or b"{}")
    except ValueError:
        doc = {}
    return code, (doc if isinstance(doc, dict) else {}), hdrs


def _well_known(base: str, name: str) -> list[str]:
    u = urllib.parse.urlsplit(base)
    root, path = f"{u.scheme}://{u.netloc}", u.path.rstrip("/")
    return [f"{root}/.well-known/{name}{path}", f"{root}/.well-known/{name}"] if path else [f"{root}/.well-known/{name}"]


def discover(mcp_url: str) -> dict:
    """The authorization server's endpoints for this MCP server."""
    code, _, hdrs = _req(mcp_url, {"jsonrpc": "2.0", "id": 0, "method": "initialize",
                                   "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                              "clientInfo": {"name": "broucode", "version": "0.1"}}},
                         headers={"Accept": "application/json, text/event-stream"})
    challenge = next((v for k, v in hdrs.items() if k.lower() == "www-authenticate"), "")
    m = re.search(r'resource_metadata="([^"]+)"', challenge)
    prm = {}
    for url in ([m.group(1)] if m else []) + _well_known(mcp_url, "oauth-protected-resource"):
        c, doc, _ = _req(url)
        if c == 200 and doc.get("authorization_servers"):
            prm = doc
            break
    issuer = (prm.get("authorization_servers") or [None])[0] or "{0.scheme}://{0.netloc}".format(urllib.parse.urlsplit(mcp_url))
    meta = {}
    for url in _well_known(issuer, "oauth-authorization-server") + _well_known(issuer, "openid-configuration"):
        c, doc, _ = _req(url)
        if c == 200 and doc.get("authorization_endpoint") and doc.get("token_endpoint"):
            meta = doc
            break
    if not meta:
        raise OAuthError(f"{mcp_url} does not publish OAuth metadata (got HTTP {code}); use a token instead")
    if "S256" not in (meta.get("code_challenge_methods_supported") or ["S256"]):
        raise OAuthError("the authorization server does not support PKCE S256, which OAuth 2.1 requires")
    return {"resource": prm.get("resource") or mcp_url, "authorization_endpoint": meta["authorization_endpoint"],
            "token_endpoint": meta["token_endpoint"], "registration_endpoint": meta.get("registration_endpoint"),
            "scopes": prm.get("scopes_supported") or []}


def _client_id(name: str, meta: dict, redirect_uri: str, given: str | None) -> str:
    if given:
        return given
    saved = vault.load().get(name, {})
    if saved.get("oauth_client_id") and saved.get("oauth_redirect_uri") == redirect_uri:
        return saved["oauth_client_id"]
    if not meta["registration_endpoint"]:
        raise OAuthError("this server has no dynamic client registration: register an app with it and add the "
                         "connector with --client-id")
    code, doc, _ = _req(meta["registration_endpoint"], {
        "client_name": "BrouCode", "redirect_uris": [redirect_uri], "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"], "token_endpoint_auth_method": "none"})
    if code not in (200, 201) or not doc.get("client_id"):
        raise OAuthError(f"client registration failed (HTTP {code}): {str(doc.get('error_description') or doc)[:200]}")
    vault.set_many(name, {"oauth_client_id": doc["client_id"], "oauth_redirect_uri": redirect_uri})
    return doc["client_id"]


def begin(name: str, mcp_url: str, redirect_uri: str, client_id: str | None = None) -> str:
    """Start a sign-in; returns the URL to open in the browser."""
    meta = discover(mcp_url)
    cid = _client_id(name, meta, redirect_uri, client_id)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    PENDING[state] = {"name": name, "verifier": verifier, "client_id": cid, "redirect_uri": redirect_uri,
                      "token_endpoint": meta["token_endpoint"], "resource": meta["resource"], "t": time.time()}
    q = {"response_type": "code", "client_id": cid, "redirect_uri": redirect_uri, "code_challenge": challenge,
         "code_challenge_method": "S256", "state": state, "resource": meta["resource"]}
    if meta["scopes"]:
        q["scope"] = " ".join(meta["scopes"])
    sep = "&" if "?" in meta["authorization_endpoint"] else "?"
    return meta["authorization_endpoint"] + sep + urllib.parse.urlencode(q)


def _save_tokens(name: str, doc: dict, extra: dict) -> None:
    if not doc.get("access_token"):
        raise OAuthError(f"no access token in the answer: {str(doc.get('error_description') or doc.get('error') or doc)[:200]}")
    vault.set_many(name, {**extra, "oauth_access_token": doc["access_token"],
                          "oauth_refresh_token": doc.get("refresh_token") or vault.get_secret(name, "oauth_refresh_token"),
                          "oauth_expires_at": str(int(time.time() + int(doc["expires_in"]))) if doc.get("expires_in") else ""})


def complete(state: str, code: str) -> str:
    """Finish a sign-in from the redirect's ?state=&code=; returns the connector name."""
    p = PENDING.pop(state or "", None)
    if not p or time.time() - p["t"] > 900:
        raise OAuthError("unknown or expired sign-in; start it again")
    status, doc, _ = _req(p["token_endpoint"], {
        "grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect_uri"], "client_id": p["client_id"],
        "code_verifier": p["verifier"], "resource": p["resource"]}, form=True)
    if status != 200:
        raise OAuthError(f"token exchange failed (HTTP {status}): {doc.get('error_description') or doc.get('error') or ''}")
    _save_tokens(p["name"], doc, {"oauth_client_id": p["client_id"], "oauth_token_endpoint": p["token_endpoint"],
                                  "oauth_resource": p["resource"]})
    return p["name"]


def access_token(name: str) -> str | None:
    """The connector's current access token, refreshed first when it has expired (None: not signed in)."""
    s = vault.load().get(name, {})
    token = s.get("oauth_access_token")
    if not token:
        return None
    expires = int(s.get("oauth_expires_at") or 0)
    if expires and time.time() > expires - 60 and s.get("oauth_refresh_token"):
        status, doc, _ = _req(s["oauth_token_endpoint"], {"grant_type": "refresh_token", "refresh_token": s["oauth_refresh_token"],
                                                          "client_id": s.get("oauth_client_id", ""),
                                                          "resource": s.get("oauth_resource", "")}, form=True)
        if status != 200:
            return None   # refresh refused: the user signs in again
        _save_tokens(name, doc, {})
        token = doc["access_token"]
    return token


def signed_in(name: str) -> bool:
    return bool(vault.get_secret(name, "oauth_access_token"))


def login_cli(name: str, mcp_url: str, client_id: str | None = None, open_browser=None, timeout_s: float = 300) -> str:
    """Terminal sign-in: a one-shot loopback server receives the redirect (RFC 8252)."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    got: dict = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            try:
                got["name"] = complete(q.get("state", ""), q.get("code", "")) if "code" in q else None
                msg = "Signed in. You can close this tab and go back to BrouCode."
                if "code" not in q:
                    got["error"] = q.get("error_description") or q.get("error") or "no code"
                    msg = f"Sign-in failed: {got['error']}"
            except OAuthError as exc:
                got["error"], msg = str(exc), f"Sign-in failed: {exc}"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(msg.encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    url = begin(name, mcp_url, f"http://127.0.0.1:{srv.server_port}/callback", client_id)
    print(f"Sign in to {name} in your browser:\n  {url}")
    (open_browser or __import__("webbrowser").open)(url)
    t = threading.Thread(target=srv.handle_request, daemon=True)
    srv.timeout = timeout_s
    t.start()
    t.join(timeout_s + 5)
    srv.server_close()
    if got.get("error") or not got.get("name"):
        raise OAuthError(got.get("error") or "no answer from the browser in time")
    return got["name"]
