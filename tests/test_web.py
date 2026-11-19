"""Web research (search, fetch, citations), the static-site check, and building a site with no test suite."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from broucode import web
from broucode.agent import Agent, Budgets, Options
from broucode.providers import ScriptedProvider
from broucode.runner import Runner
from broucode.session import Session
from broucode.skills import load_skills
from broucode.workspace import Workspace
from tests.conftest import git_init
from tests.test_agent_integration import TEST_CMD

PAGE = """<!doctype html><html><head><title>Pricing rules | Docs</title><style>.x{}</style></head>
<body><nav>Home | About</nav><script>alert(1)</script><h1>Discounts</h1><p>A 0% discount keeps the price.</p>
<ul><li>Rule one</li><li>Rule two</li></ul><footer>(c) 2026</footer></body></html>"""


def serve(routes: dict):
    """A tiny local web server: path -> (content type, body)."""
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            ctype, body = routes.get(self.path.split("?")[0], ("text/plain", None))
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write((body if body is not None else "missing").encode())

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


def test_html_to_text_keeps_content_drops_chrome():
    title, text = web.html_to_text(PAGE)
    assert title == "Pricing rules | Docs"
    assert "# Discounts" in text and "A 0% discount keeps the price." in text and "- Rule one" in text
    assert "alert" not in text and "Home | About" not in text and "2026" not in text and ".x{}" not in text


def test_fetch_refuses_local_addresses_and_other_schemes():
    srv, base = serve({"/p": ("text/html", PAGE)})
    try:
        with pytest.raises(web.WebError, match="local or private"):
            web.fetch(base + "/p")
        for bad in ("file:///etc/passwd", "ftp://example.com/x", "javascript:alert(1)"):
            with pytest.raises(web.WebError, match="only http"):
                web.fetch(bad)
        page = web.fetch(base + "/p", allow_private=True)        # allowed only when the caller says so
        assert page["title"] == "Pricing rules | Docs" and "0% discount" in page["text"]
        with pytest.raises(web.WebError, match="HTTP 404"):
            web.fetch(base + "/missing", allow_private=True)
    finally:
        srv.shutdown()


def test_searxng_backend_and_engine_choice(monkeypatch):
    results = {"results": [{"title": "Discount docs", "url": "https://docs.example.org/discounts", "content": "0%  keeps\n price"},
                           {"title": "no url"}]}
    srv, base = serve({"/search": ("application/json", json.dumps(results))})
    try:
        assert web.backend({"searxng_url": base}) == "searxng"
        hits = web.search("discount zero", {"searxng_url": base})
        assert hits == [{"title": "Discount docs", "url": "https://docs.example.org/discounts", "snippet": "0% keeps price"}]
    finally:
        srv.shutdown()
    monkeypatch.delenv("BRAVE_API_KEY", raising=False)
    assert web.backend({}) == "duckduckgo"
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    assert web.backend({}) == "brave"
    with pytest.raises(web.WebError, match="unknown search engine"):
        web.search("x", {"engine": "altavista"})


def test_duckduckgo_html_parser(monkeypatch):
    sample = ('<div class="result"><a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fpeps.python.org%2Fpep-0008%2F&amp;rut=x">'
              'PEP 8 &ndash; Style Guide</a><a class="result__snippet" href="#">The <b>style</b> guide for Python code.</a></div>'
              '<div class="result"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a></div>'
              '<div class="result"><a class="result__a" href="https://example.org/b">Second</a></div>')
    monkeypatch.setattr(web, "http_get", lambda url, **k: ("text/html", sample.encode()))
    hits = web.search("pep 8", {"engine": "duckduckgo"})
    assert hits[0] == {"title": "PEP 8 – Style Guide", "url": "https://peps.python.org/pep-0008/", "snippet": "The style guide for Python code."}
    assert [h["url"] for h in hits] == ["https://peps.python.org/pep-0008/", "https://example.org/b"]   # the ad is dropped


def test_site_check(tmp_path):
    (tmp_path / "index.html").write_text('<link rel="stylesheet" href="style.css"><a href="about.html#team">About</a>'
                                         '<a href="https://example.org">x</a><a href="#top">top</a><img src="img/logo.svg">'
                                         '<a href="docs/">Docs</a><a href="mailto:a@b.c">mail</a>')
    ok, msg = web.site_check(str(tmp_path), ["index.html"])
    assert not ok and "style.css not found" in msg and "about.html#team not found" in msg and "img/logo.svg" in msg
    assert "example.org" not in msg and "#top" not in msg and "mailto" not in msg and "docs/ not found" in msg
    for f in ("style.css", "about.html", "img/logo.svg", "docs/index.html"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("")
    ok, msg = web.site_check(str(tmp_path), ["index.html", "about.html", "docs/index.html"])
    assert ok and "3 page(s)" in msg
    assert web.site_check(str(tmp_path), ["style.css"]) == (False, "no HTML pages to check")


def agent_for(repo: Path, script, web_cfg=None, approver=lambda p: "yes", task="q"):
    ws = Workspace(repo)
    log = []
    a = Agent(ws, ScriptedProvider(script), Runner(ws, TEST_CMD, mode="local", timeout_s=60), Session.create(str(repo), task),
              approver, Budgets(), Options(repo_map=False), ui=log.append, skills=load_skills(repo), web=web_cfg)
    a.log = log
    return a


def test_research_turn_numbers_sources_and_guards_unknown_urls(tmp_path, monkeypatch, shop):
    monkeypatch.setattr(web, "_public", lambda host: True)     # the local test server stands in for the internet
    pages = {"/doc": ("text/html", PAGE), "/other": ("text/html", "<title>Other</title><p>elsewhere</p>")}
    srv, base = serve(pages)
    pages["/search"] = ("application/json", json.dumps({"results": [
        {"title": "Discount docs", "url": base + "/doc", "content": "rules"},
        {"title": "Blog", "url": "https://blog.example.org/x", "content": "opinion"}]}))
    asked = []
    script = [{"tool": "web_search", "args": {"query": "zero percent discount"}},
              {"tool": "web_fetch", "args": {"url": base + "/doc"}},
              {"tool": "web_fetch", "args": {"url": base + "/other"}},          # not in results: the user is asked
              {"tool": "finish", "args": {"summary": "A 0% discount keeps the price [1].\n\nSources:\n[1] Discount docs"}}]
    try:
        agent = agent_for(shop, script, {"searxng_url": base}, approver=lambda req: asked.append(req.command) or "no")
        out = agent.run("/research does a zero percent discount keep the price?", plan=True)
    finally:
        srv.shutdown()
    assert out.status == "planned" and out.stop_reason.startswith("answer ready")
    assert out.sources[0] == {"url": base + "/doc", "title": "Discount docs"} and len(out.sources) == 2
    msgs = "\n".join(m["content"] or "" for m in agent.session.data["messages"])
    assert "Web access is on" in msgs and "web_search(query" in msgs and '<skill name="research">' in msgs
    assert f"[1] Discount docs\n{base}/doc" in msgs and "Source [1]: Pricing rules | Docs" in msgs
    assert asked == [f"open {base}/other"] and "did NOT allow" in msgs
    assert out.counters["web_searches"] == 1 and out.counters["web_pages"] == 1 and out.diff == ""


def test_web_tools_are_off_unless_turned_on(shop):
    agent = agent_for(shop, [{"tool": "web_search", "args": {"query": "x"}}, {"tool": "finish", "args": {"summary": "s"}}])
    agent.run("anything", plan=True)
    msgs = "\n".join(m["content"] or "" for m in agent.session.data["messages"])
    assert "web access is off" in msgs and "web_search(" not in agent.session.data["messages"][0]["content"]


def test_website_without_tests_is_verified_by_the_site_check(tmp_path):
    repo = tmp_path / "site"
    repo.mkdir()
    (repo / "README.md").write_text("my site\n")
    git_init(repo)
    page = '<!doctype html><html lang="en"><link rel="stylesheet" href="style.css"><h1>Hi</h1></html>'
    script = [{"tool": "propose_patch", "args": {"path": "index.html", "create": True, "edits": [{"old": "", "new": page}]}},
              {"tool": "finish", "args": {"summary": "built"}},                      # style.css is missing: rejected
              {"tool": "propose_patch", "args": {"path": "style.css", "create": True, "edits": [{"old": "", "new": "h1{color:teal}\n"}]}},
              {"tool": "finish", "args": {"summary": "built the page"}}]
    agent = agent_for(repo, script)
    out = agent.run("/website a hello page")
    assert out.status == "verified" and "site check passed" in out.stop_reason, out
    msgs = "\n".join(m["content"] or "" for m in agent.session.data["messages"])
    assert "style.css not found" in msgs and "This project has no tests" in msgs


def test_folder_without_tests_or_pages_finishes_unverified(tmp_path):
    repo = tmp_path / "scripts"
    repo.mkdir()
    (repo / "notes.txt").write_text("a\n")
    git_init(repo)
    script = [{"tool": "read_file", "args": {"path": "notes.txt"}},
              {"tool": "propose_patch", "args": {"path": "notes.txt", "edits": [{"old": "a\n", "new": "b\n"}]}},
              {"tool": "finish", "args": {"summary": "edited"}}]
    out = agent_for(repo, script).run("change a to b")
    assert out.status == "unverified" and "no tests" in out.stop_reason
    assert not any("exit 5" in u for u in out.unresolved)          # "no tests" is not reported as a failing run


def test_cli_new_research_and_remote_connector(tmp_path, monkeypatch, capsys):
    from broucode.cli import main
    dest = tmp_path / "my-site"
    assert main(["new", str(dest)]) == 0 and (dest / ".git").is_dir()
    assert main(["new", str(dest)]) == 2 and (dest / ".git").is_dir()     # not empty: refused, nothing wiped
    script = [{"tool": "finish", "args": {"summary": "Nothing found online [1]."}}]
    cfg = tmp_path / "c.toml"
    cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = [' + json.dumps(json.dumps(script[0])) + "]\n")
    capsys.readouterr()
    assert main(["--config", str(cfg), "research", "what is new?", "--repo", str(dest), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "planned" and out["summary"].startswith("Nothing found")
    assert main(["connector", "add", "tracker", "--url", "https://t.example.com/mcp", "--header", "Authorization: Bearer ${T_TOKEN}"]) == 0
    capsys.readouterr()
    assert main(["connector", "list"]) == 0 and "https://t.example.com/mcp" in "".join(capsys.readouterr())
