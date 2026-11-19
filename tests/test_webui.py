"""`broucode ui` over real HTTP, with a scripted model (no inference)."""
import http.client
import sys
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from broucode.config import load_config
from broucode.webui import make_server

FIX = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
    {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}}
CART = {"tool": "propose_patch", "args": {"path": "shop/cart.py", "edits": [
    {"old": "        if item.discount_percent:\n", "new": "        if item.discount_percent is not None:\n"}]}}
SCRIPT = [{"tool": "read_file", "args": {"path": "shop/pricing.py"}}, FIX, {"tool": "run_tests", "args": {}},
          {"tool": "finish", "args": {"summary": "Fixed the zero-percent case in pricing."}},
          {"tool": "read_file", "args": {"path": "shop/cart.py"}}, CART, {"tool": "run_tests", "args": {}},
          {"tool": "finish", "args": {"summary": "Cart now keeps the price for 0% items."}}]


@pytest.fixture
def ui(tmp_path, shop):
    cfg_path = tmp_path / "config.toml"
    script = ", ".join("'" + json.dumps(s) + "'" for s in SCRIPT)
    cfg_path.write_text(f'default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = [{script}]\n[runner]\nmode = "local"\n')
    args = SimpleNamespace(config=str(cfg_path), repo=str(shop), profile=None, allow_remote=False, runner=None,
                           test_cmd=None, yes=False, max_calls=None)
    server = make_server(load_config(str(cfg_path)), args)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def call(server, method, path, body=None, token=True, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)
    headers = {"Content-Type": "application/json", "Host": host or f"127.0.0.1:{server.server_port}"}
    if token:
        headers["X-BrouCode-Token"] = server.app.token
    conn.request(method, path, json.dumps(body) if body is not None else None, headers)
    r = conn.getresponse()
    data = r.read()
    return r.status, (json.loads(data) if r.getheader("Content-Type", "").startswith("application/json") else data.decode())


def wait_for(server, pred, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        _, s = call(server, "GET", "/api/state?since=0")
        if pred(s):
            return s
        time.sleep(0.1)
    raise AssertionError(f"timed out; last state: {s}")


def results(s):
    return [e["outcome"] for e in s["events"] if e["kind"] == "result"]


def test_page_is_self_contained_and_carries_token(ui):
    code, html = call(ui, "GET", "/")
    assert code == 200 and ui.app.token in html and "__TOKEN__" not in html and "<title>BrouCode</title>" in html
    assert "http://" not in html.replace("http://www.w3.org/2000/svg", "") and "https://" not in html
    assert '"data:image/webp;base64,' in html and "__BROU__" not in html          # the symbol is inlined, not fetched
    assert '"shades":' in html and "__SPRITE__" not in html                       # so is the pixel mascot


def test_conversation_review_apply_verify_then_follow_up(ui, shop):
    assert call(ui, "POST", "/api/send", {"text": "fix zero discount", "repo": str(shop)})[0] == 200
    s = wait_for(ui, lambda s: s.get("pending"))
    assert s["status"] == "awaiting_approval" and "+    if percent is None:" in s["pending"]["diff"]
    assert "percent or DEFAULT" in (shop / "shop" / "pricing.py").read_text()      # nothing written before approval
    assert call(ui, "POST", "/api/send", {"text": "again"})[0] == 409               # one turn at a time
    assert call(ui, "POST", "/api/approve", {"id": "nope", "decision": "yes"})[0] == 409
    assert call(ui, "POST", "/api/approve", {"id": s["pending"]["id"], "decision": "yes"})[0] == 200
    s = wait_for(ui, lambda s: s["status"] == "idle" and results(s))
    kinds = [e["kind"] for e in s["events"] if e["kind"] != "config"]  # config is logged while the agent is built
    assert kinds[0] == "user" and "edit" in kinds and "assistant" in kinds and kinds[-1] == "result"
    assert next(e for e in s["events"] if e["kind"] == "tool")["tool"] == "read_file"
    first = results(s)[0]
    assert first["status"] == "verified" and first["summary"].startswith("Fixed the zero-percent")
    session = s["session"]
    # follow-up in the same session, auto-accepting edits this time
    assert call(ui, "POST", "/api/send", {"text": "also fix the cart", "auto_approve": True})[0] == 200
    s = wait_for(ui, lambda s: s["status"] == "idle" and len(results(s)) == 2)
    assert s["session"] == session                                                   # same session continued
    last = results(s)[-1]
    assert last["status"] == "verified" and "shop/cart.py" in last["diff"] and "shop/pricing.py" in last["diff"]
    assert any(e["kind"] == "approve" and "auto-accept" in e["text"] for e in s["events"])
    # undo restores both files, then a new session starts clean
    code, r = call(ui, "POST", "/api/undo", {})
    assert code == 200 and sorted(r["restored"]) == ["shop/cart.py", "shop/pricing.py"]
    assert "percent or DEFAULT" in (shop / "shop" / "pricing.py").read_text()
    assert call(ui, "POST", "/api/new", {})[0] == 200 and call(ui, "GET", "/api/state")[1]["session"] is None


def test_stop_while_awaiting_approval_writes_nothing(ui, shop):
    call(ui, "POST", "/api/send", {"text": "fix", "repo": str(shop)})
    wait_for(ui, lambda s: s.get("pending"))
    call(ui, "POST", "/api/cancel", {})
    s = wait_for(ui, lambda s: s["status"] == "idle" and results(s))
    assert results(s)[-1]["status"] == "cancelled"
    assert "percent or DEFAULT" in (shop / "shop" / "pricing.py").read_text()


def test_live_mode_switch(ui, shop):
    call(ui, "POST", "/api/send", {"text": "fix", "repo": str(shop)})
    wait_for(ui, lambda s: s.get("pending"))
    assert call(ui, "POST", "/api/mode", {"auto_approve": True})[0] == 200
    assert call(ui, "GET", "/api/state")[1]["auto"] is True
    call(ui, "POST", "/api/cancel", {})


def test_security_and_validation(ui, shop):
    assert call(ui, "POST", "/api/send", {"text": "x", "repo": str(shop)}, token=False)[0] == 403
    assert call(ui, "GET", "/api/state", host="evil.example.com")[0] == 403
    assert call(ui, "POST", "/api/send", {"text": " ", "repo": str(shop)})[0] == 400
    assert call(ui, "POST", "/api/send", {"text": "x", "repo": "/no/such/dir"})[0] == 400
    assert call(ui, "POST", "/api/undo", {})[0] == 409
    assert call(ui, "GET", "/api/health")[1]["ok"] is True


def test_fixture_endpoint_creates_git_repo(ui):
    code, out = call(ui, "POST", "/api/fixture", {"name": "textkit"})
    assert code == 200 and "slug" in out["task"].lower()
    assert (Path(out["repo"]) / ".git").is_dir() and (Path(out["repo"]) / "textkit" / "strings.py").is_file()


def test_build_endpoint_runs_milestones(tmp_path, shop):
    import json as _json
    from broucode.config import load_config
    plan = {"tool": "finish", "args": {"summary": "1. Raise the promo to 11 percent\n2. Done"}}
    m1 = [{"tool": "read_file", "args": {"path": "shop/pricing.py"}},
          {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [{"old": "DEFAULT_PROMO_PERCENT = 10", "new": "DEFAULT_PROMO_PERCENT = 10  # promo"}]}},
          {"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "step one"}}]
    script = [plan] + m1 + [{"tool": "finish", "args": {"summary": "nothing left"}}]
    cfg = tmp_path / "b.toml"
    cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = [' + ", ".join("'" + _json.dumps(x) + "'" for x in script)
                   + ']\n[runner]\nmode = "local"\n')
    args = SimpleNamespace(config=str(cfg), repo=str(shop), profile=None, allow_remote=False, runner=None, test_cmd=None, yes=False, max_calls=None)
    server = make_server(load_config(str(cfg)), args)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        assert call(server, "POST", "/api/build", {"plan": "1. x"})[0] == 409            # no session yet
        call(server, "POST", "/api/send", {"text": "plan it", "repo": str(shop), "mode": "plan"})
        s = wait_for(server, lambda s: s["status"] == "idle" and results(s))
        assert results(s)[-1]["status"] == "planned"
        code, out = call(server, "POST", "/api/build", {"plan": results(s)[-1]["summary"], "mode": "auto"})
        assert code == 200 and len(out["milestones"]) == 2
        s = wait_for(server, lambda s: s["status"] == "idle" and len(results(s)) == 3)
        assert [r["status"] for r in results(s)[1:]] == ["verified", "verified"]
        assert sum(1 for e in s["events"] if e["kind"] == "milestone") == 2
    finally:
        server.shutdown()
        server.server_close()


def test_wrapped_totals_every_session(ui, shop):
    call(ui, "POST", "/api/send", {"text": "/fix-bug zero discount", "repo": str(shop), "auto_approve": True})
    wait_for(ui, lambda s: s["status"] == "idle" and results(s))
    code, w = call(ui, "GET", "/api/wrapped")
    assert code == 200 and w["sessions"] == 1 and w["verified"] == 1 and w["edits"] == 1
    assert w["lines_added"] == 2 and w["lines_removed"] == 1 and w["tests_run"] >= 1 and w["tests_passed"] == w["tests_run"]
    assert w["top_files"] == [["shop/pricing.py", 1]] and w["top_skills"] == [["fix-bug", 1]] and w["top_repos"] == [["shop", 1]]
    assert sum(w["hours"]) == 1 and w["tracks"][0]["title"].startswith("/fix-bug") and w["tracks"][0]["status"] == "verified"


def test_plugins_and_connectors_endpoints(ui, shop, tmp_path):
    from tests.test_plugins_review import FAKE, make_plugin
    code, out = call(ui, "POST", "/api/plugins", {"action": "add", "source": str(make_plugin(tmp_path))})
    assert code == 200 and out["installed"]["name"] == "acme" and [p["name"] for p in out["plugins"]] == ["acme"]
    assert any(s["name"] == "greet" for s in call(ui, "GET", f"/api/skills?repo={shop}")[1]["skills"])
    assert call(ui, "POST", "/api/plugins", {"action": "add", "source": "nope"})[0] == 400
    code, out = call(ui, "POST", "/api/connectors", {"action": "add", "name": "mynotes", "command": f'"{sys.executable}" "{FAKE}"'})
    assert code == 200 and {"name": "mynotes", "source": "you"}.items() <= next(c for c in out["connectors"] if c["name"] == "mynotes").items()
    code, out = call(ui, "POST", "/api/connectors", {"action": "test", "name": "mynotes", "repo": str(shop)})
    assert code == 200 and out["ok"] and out["tools"] == ["echo", "write_note"]
    assert call(ui, "POST", "/api/connectors", {"action": "remove", "name": "mynotes"})[0] == 200
    assert call(ui, "POST", "/api/plugins", {"action": "remove", "name": "acme"})[1]["plugins"] == []
    assert call(ui, "POST", "/api/plugins", {"action": "add", "source": "x"}, token=False)[0] == 403   # still needs the token


def test_review_endpoint_starts_a_read_only_turn(ui, shop):
    import subprocess
    assert call(ui, "POST", "/api/review", {"repo": str(shop)})[0] == 400          # nothing changed yet
    (shop / "shop" / "pricing.py").write_text((shop / "shop" / "pricing.py").read_text() + "\nDEBUG = True\n")
    subprocess.run(["git", "branch", "-M", "main"], cwd=shop, check=True)
    assert call(ui, "POST", "/api/review", {"repo": str(shop)})[0] == 200
    s = wait_for(ui, lambda s: s["status"] == "idle" and results(s))
    user = next(e for e in s["events"] if e["kind"] == "user")
    assert user["mode"] == "review" and user["text"] == "Review uncommitted changes (1 file)"
    assert results(s)[-1]["status"] == "planned"                                    # read-only, like a plan
