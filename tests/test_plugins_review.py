"""Plugins (Claude Code layout), connectors, and read-only code review."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from broucode.plugins import PluginError, add_connector, all_connectors, install, installed, plugin_connectors, remove, remove_connector
from broucode.review import ReviewError, change_to_review, review_request
from broucode.skills import load_skills
from tests.conftest import git_init

FAKE = str(Path(__file__).with_name("fake_mcp_server.py"))


def make_plugin(root: Path) -> Path:
    p = root / "acme-tools"
    (p / ".claude-plugin").mkdir(parents=True)
    (p / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "acme", "version": "1.2.0", "description": "Acme helpers",
                                                                  "mcpServers": {"notes": {"command": sys.executable, "args": [FAKE]}}}))
    (p / "skills" / "greet").mkdir(parents=True)
    (p / "skills" / "greet" / "SKILL.md").write_text("---\nname: greet\ndescription: say hello properly\n---\nGreet the user by name.\n")
    (p / "commands").mkdir()
    (p / "commands" / "deploy.md").write_text("---\ndescription: ship it\n---\nRun the deploy script, then check the logs.\n")
    (p / ".mcp.json").write_text(json.dumps({"mcpServers": {"files": {"command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/server.js"]},
                                                            "remote": {"type": "http", "url": "https://example.invalid/mcp"}}}))
    return p


def test_install_a_claude_code_style_plugin(tmp_path):
    info = install(str(make_plugin(tmp_path)))
    assert info == {"name": "acme", "version": "1.2.0", "description": "Acme helpers", "skills": ["greet"], "commands": ["deploy"],
                    "connectors": ["notes", "files", "remote"]}
    skills = load_skills(tmp_path)
    assert skills["greet"].source == "plugin:acme" and skills["deploy"].description == "ship it"
    conns = plugin_connectors()
    assert conns["files"]["command"] == ["node", str(Path(conns["files"]["command"][1]).parent / "server.js")]
    assert conns["files"]["command"][1].endswith("plugins/acme/server.js")                  # ${CLAUDE_PLUGIN_ROOT} filled in
    assert conns["remote"]["url"] == "https://example.invalid/mcp"                         # remote (HTTP) servers too
    with pytest.raises(PluginError, match="already installed"):
        install(str(make_plugin(tmp_path / "again")))
    remove("acme")
    assert installed() == [] and "greet" not in load_skills(tmp_path)


def test_bad_plugin_sources_are_refused(tmp_path):
    with pytest.raises(PluginError, match="folder or a git URL"):
        install("not a path or url")
    (tmp_path / "empty").mkdir()
    with pytest.raises(PluginError, match="does not look like a plugin"):
        install(str(tmp_path / "empty"))
    with pytest.raises(PluginError, match="not a valid name"):
        remove("../etc")


def test_the_real_ponytail_plugin_installs_if_present():
    src = Path("/root/.claude/plugins/cache/ponytail/ponytail/5.3.3")
    if not src.is_dir():
        pytest.skip("ponytail plugin not on this machine")
    info = install(str(src))
    assert info["name"] == "ponytail" and {"ponytail", "ponytail-review"} <= set(info["skills"])


def test_connectors_you_add_and_precedence(tmp_path):
    add_connector("notes", [sys.executable, FAKE], ["echo"])
    install(str(make_plugin(tmp_path)))
    cfg = {"mcp": {"servers": {"files": {"command": ["python3", "files.py"]}}}}
    conns = all_connectors(cfg)
    assert conns["notes"]["source"] == "you" and conns["notes"]["allow_tools"] == ["echo"]   # yours beat the plugin's
    assert conns["files"]["source"] == "config"                                              # the config file beats both
    remove_connector("notes")
    assert all_connectors({})["notes"]["source"] == "plugin:acme"
    with pytest.raises(PluginError):
        remove_connector("files")


def test_review_collects_branch_and_uncommitted_changes(shop):
    def git(*a):
        subprocess.run(["git", *a], cwd=shop, check=True, capture_output=True)
    git("branch", "-M", "main")
    with pytest.raises(ReviewError, match="Nothing to review"):
        change_to_review(str(shop))
    git("checkout", "-q", "-b", "feature")
    (shop / "shop" / "pricing.py").write_text((shop / "shop" / "pricing.py").read_text().replace("percent or DEFAULT_PROMO_PERCENT", "percent if percent else DEFAULT_PROMO_PERCENT"))
    git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qam", "tweak")
    (shop / "shop" / "cart.py").write_text((shop / "shop" / "cart.py").read_text() + "# todo\n")
    (shop / "NOTES.md").write_text("new\n")
    label, diff = change_to_review(str(shop))
    assert "against main" in label and "NOTES.md" in label
    assert "percent if percent else" in diff and "+# todo" in diff
    req = review_request(label, diff)
    assert req.startswith("/code-review Review the changes on this branch") and "(2 files, +2 -1)" in req


def test_review_command_is_read_only(shop, tmp_path, capsys):
    from broucode.cli import main
    subprocess.run(["git", "branch", "-M", "main"], cwd=shop, check=True)
    (shop / "shop" / "pricing.py").write_text((shop / "shop" / "pricing.py").read_text() + "\nDEBUG = True\n")
    script = [{"tool": "read_file", "args": {"path": "shop/pricing.py"}},
              {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [{"old": "DEBUG = True", "new": ""}]}},
              {"tool": "finish", "args": {"summary": "low · shop/pricing.py:21 · DEBUG flag left on · remove it"}}]
    cfg = tmp_path / "c.toml"
    cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = [' + ", ".join("'" + json.dumps(x) + "'" for x in script)
                   + ']\n[runner]\nmode = "local"\n')
    assert main(["--config", str(cfg), "review", "--repo", str(shop), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "planned" and "DEBUG flag left on" in out["review"] and out["reviewed"] == "uncommitted changes"
    assert "DEBUG = True" in (shop / "shop" / "pricing.py").read_text()                      # the review changed nothing


def test_show_diff_in_a_review_shows_the_change_under_review(shop):
    from tests.test_agent_integration import make_agent
    agent = make_agent(shop, [{"tool": "show_diff", "args": {}}, {"tool": "finish", "args": {"summary": "ok"}}])
    agent.session.data["review_diff"] = "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n"
    agent.run("/code-review look", plan=True)
    out = [m["content"] for m in agent.session.data["messages"] if m["content"].startswith('<tool_output name="show_diff"')][0]
    assert "The change under review" in out and "+b" in out


def test_read_only_sessions_accept_a_prose_answer_and_bare_text_finish(shop):
    from broucode.providers import parse_tool_text
    from tests.test_agent_integration import make_agent
    assert parse_tool_text('{"tool": "finish", "args": "1. Severity: high"}').args == {"summary": "1. Severity: high"}
    prose = "1. Severity: High\n   File: shop/pricing.py:L14\n   What is wrong: the discount now increases the price " * 3
    agent = make_agent(shop, [{"tool": "read_file", "args": {"path": "shop/pricing.py"}}, prose])
    out = agent.run("/code-review look", plan=True)
    assert out.status == "planned" and out.summary.startswith("1. Severity: High") and out.counters["format_errors"] == 0
    agent2 = make_agent(shop, [prose, {"tool": "finish", "args": {"summary": "x"}}])            # outside read-only: still an error
    assert agent2.run("fix it").counters["format_errors"] == 1
