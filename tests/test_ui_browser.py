"""The web app in a real browser (Chromium via Playwright): buttons, scrolling, and VS Code's Simple Browser.

The page is checked twice: as a normal tab, and inside a frame restricted like VS Code's Simple Browser (no dialogs,
no pop-ups, no Clipboard API). Needs Node.js with Playwright; skipped otherwise.
"""
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

CHECKS = Path(__file__).with_name("ui") / "checks.js"
HOST = """<!doctype html><meta charset="utf-8"><title>Simple Browser stand-in</title>
<style>html,body{margin:0;height:100%}iframe{border:0;width:100%;height:100%}</style>
<iframe id="f" sandbox="allow-scripts allow-forms allow-same-origin allow-downloads"></iframe>
<script>document.getElementById("f").src = location.hash.slice(1);</script>"""


def _node_with_playwright():
    node = shutil.which("node")
    if node and subprocess.run([node, "-e", "require('playwright')"], capture_output=True, timeout=30).returncode == 0:
        return node
    return None


NODE = _node_with_playwright()
pytestmark = pytest.mark.skipif(not NODE, reason="needs Node.js with Playwright")

READS = [{"tool": "search_text", "args": {"pattern": p}} for p in ("discount", "percent", "DEFAULT_PROMO_PERCENT", "cart",
                                                                    "def ", "price", "total", "tax", "round", "class ")] + \
        [{"tool": "read_file", "args": {"path": f}} for f in ("shop/cart.py", "shop/pricing.py", "tests/test_pricing.py")]
FIX = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
    {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}}
SCRIPT = READS + [FIX, {"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "Fixed the zero-percent case."}}]


@pytest.fixture
def app(tmp_path, monkeypatch):
    from broucode import providers
    from broucode.config import load_config
    from broucode.webui import make_server
    plain = providers.ScriptedProvider.complete

    def like_a_model(self, messages):   # takes a moment and types its reply, so streaming and scrolling are exercised
        r = plain(self, messages)
        if getattr(self, "on_text", None):
            for i in range(0, len(r.text), 40):
                self.on_text(r.text[: i + 40])
                time.sleep(0.02)
        time.sleep(0.2)
        return r
    monkeypatch.setattr(providers.ScriptedProvider, "complete", like_a_model)
    cfg = tmp_path / "c.toml"
    cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = ['
                   + ", ".join(json.dumps(json.dumps(s)) for s in SCRIPT) + ']\n[runner]\nmode = "local"\n')
    args = SimpleNamespace(config=str(cfg), repo=str(tmp_path), profile=None, allow_remote=False, runner=None, test_cmd=None,
                           yes=False, max_calls=None)
    server = make_server(load_config(str(cfg)), args)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "host.html").write_text(HOST)
    yield server, tmp_path / "host.html"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("mode", ["direct", "iframe"])
def test_web_app_in_a_browser(app, mode):
    server, host = app
    out = subprocess.run([NODE, str(CHECKS), f"http://127.0.0.1:{server.server_port}/", mode, str(host)],
                         capture_output=True, text=True, timeout=240)
    r = json.loads(out.stdout.strip().splitlines()[-1])
    assert "crashed" not in r, r
    expected = {"idleFrames": 0, "composerVisible": True, "userBubbleShown": True, "followsAtBottom": True, "scrollUpKept": True,
                "latestShown": True, "approvalShown": True, "diffColoured": True, "phaseAtApproval": "Edit", "result": True, "resultInView": True,
                "copy": "Copied", "rewindAsksTwice": True, "rewindWorked": True, "previewOpens": True, "newTabHandled": True,
                "modeCycles": True, "paletteOpens": True, "pluginsOpen": True, "secondDemoShown": True, "newSessionHome": True,
                "errors": []}
    r["result"] = r.get("result", "").startswith("Verified: your full test suite passes")
    got = {k: r.get(k) for k in expected}
    assert r["scrollable"] > 40, r        # enough content for the scroll checks to mean something
    assert got == expected, {k: (got[k], v) for k, v in expected.items() if got[k] != v}
