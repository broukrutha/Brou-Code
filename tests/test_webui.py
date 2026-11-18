"""`codeagent ui` over real HTTP, with a scripted model (no inference)."""
import http.client
import json
import threading
import time
from types import SimpleNamespace

import pytest

from codeagent.config import load_config
from codeagent.webui import make_server

SCRIPT = [
    {"tool": "read_file", "args": {"path": "shop/pricing.py"}},
    {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
        {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}},
    {"tool": "run_tests", "args": {}},
    {"tool": "finish", "args": {"summary": "fixed"}},
]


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
        headers["X-Codeagent-Token"] = server.app.token
    conn.request(method, path, json.dumps(body) if body is not None else None, headers)
    r = conn.getresponse()
    data = r.read()
    return r.status, (json.loads(data) if r.getheader("Content-Type", "").startswith("application/json") else data.decode())


def wait_for(server, pred, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        _, s = call(server, "GET", "/api/state")
        if pred(s):
            return s
        time.sleep(0.1)
    raise AssertionError(f"timed out; last state: {s}")


def test_page_has_token_and_no_external_resources(ui):
    code, html = call(ui, "GET", "/")
    assert code == 200 and ui.app.token in html and "__TOKEN__" not in html
    assert "http://" not in html.replace("http://127.0.0.1", "") and "https://" not in html


def test_full_flow_run_review_apply_verify(ui, shop):
    code, out = call(ui, "POST", "/api/run", {"task": "fix zero discount", "repo": str(shop)})
    assert code == 200, out
    s = wait_for(ui, lambda s: s.get("pending"))
    assert s["status"] == "awaiting_approval" and "+    if percent is None:" in s["pending"]["diff"]
    assert "percent or DEFAULT" in (shop / "shop" / "pricing.py").read_text()  # nothing written before approval
    assert call(ui, "POST", "/api/run", {"task": "again"})[0] == 409            # one run at a time
    assert call(ui, "POST", "/api/approve", {"id": "nope", "decision": "yes"})[0] == 409
    assert call(ui, "POST", "/api/approve", {"id": s["pending"]["id"], "decision": "yes"})[0] == 200
    s = wait_for(ui, lambda s: s["status"] == "done")
    last = s["outcome"]["tests"][-1]
    assert s["outcome"]["status"] == "verified" and last["exit_code"] == 0 and last["target"] == ""  # full suite
    assert "if percent is None" in (shop / "shop" / "pricing.py").read_text()
    _, all_events = call(ui, "GET", "/api/state?since=0")
    assert any(e.startswith("[test]") for e in all_events["events"])


def test_stop_while_awaiting_approval_writes_nothing(ui, shop):
    call(ui, "POST", "/api/run", {"task": "fix", "repo": str(shop)})
    wait_for(ui, lambda s: s.get("pending"))
    call(ui, "POST", "/api/cancel", {})
    s = wait_for(ui, lambda s: s["status"] == "done")
    assert s["outcome"]["status"] == "cancelled"
    assert "percent or DEFAULT" in (shop / "shop" / "pricing.py").read_text()


def test_security_gates(ui, shop):
    assert call(ui, "POST", "/api/run", {"task": "x", "repo": str(shop)}, token=False)[0] == 403
    assert call(ui, "GET", "/api/state", host="evil.example.com")[0] == 403
    assert call(ui, "POST", "/api/run", {"task": "", "repo": str(shop)})[0] == 400
    assert call(ui, "POST", "/api/run", {"task": "x", "repo": "/no/such/dir"})[0] == 400


def test_fixture_endpoint_creates_git_repo(ui):
    code, out = call(ui, "POST", "/api/fixture", {"name": "textkit"})
    assert code == 200 and "slug" in out["task"].lower()
    from pathlib import Path
    assert (Path(out["repo"]) / ".git").is_dir() and (Path(out["repo"]) / "textkit" / "strings.py").is_file()
