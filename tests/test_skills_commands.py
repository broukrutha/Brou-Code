"""Skills, project instructions, @mentions, plan mode, the permission-gated run_command tool, --json."""
import json

from broucode.agent import CommandRequest, Options
from broucode.skills import expand_invocation, load_project_notes, load_skills, parse_skill
from tests.test_agent_integration import READ_PRICING, TASK, make_agent, pricing

FIX = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
    {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}}
FINISH = {"tool": "finish", "args": {"summary": "done"}}


def user_text(agent):
    return "\n".join(m["content"] for m in agent.session.data["messages"] if m["role"] == "user")


def test_builtin_skills_load_and_project_overrides(shop):
    skills = load_skills(shop)
    assert {"fix-bug", "add-tests", "code-review", "init", "java-maven-junit"} <= set(skills)
    assert all(s.description and s.body for s in skills.values())
    d = shop / ".broucode" / "skills" / "fix-bug"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text("---\nname: fix-bug\ndescription: our house rules\n---\nAlways ask the cat.\n")
    (shop / ".claude" / "skills" / "deploy").mkdir(parents=True)
    (shop / ".claude" / "skills" / "deploy" / "SKILL.md").write_text("---\ndescription: ship it\n---\nRun make deploy.\n")
    skills = load_skills(shop)
    assert skills["fix-bug"].source == "project" and "cat" in skills["fix-bug"].body
    assert skills["deploy"].description == "ship it"                       # Claude Code skill folders work too


def test_invalid_skill_names_are_ignored(tmp_path):
    p = tmp_path / "Bad Name!" / "SKILL.md"
    p.parent.mkdir()
    p.write_text("---\nname: Bad Name!\ndescription: x\n---\nbody")
    assert parse_skill(p, "project") is None


def test_skills_listed_and_loaded_by_model(shop):
    agent = make_agent(shop, [{"tool": "use_skill", "args": {"name": "fix-bug"}}, FINISH])
    agent.skills = load_skills(shop)
    agent.run(TASK)
    msgs = agent.session.data["messages"]
    assert "- fix-bug:" in msgs[0]["content"]                                   # names + descriptions only
    assert "Restate the wrong behaviour" not in msgs[0]["content"]              # body loaded on demand
    assert any('<skill name="fix-bug">' in m["content"] and "root cause" in m["content"] for m in msgs)


def test_user_slash_invocation_expands_skill(shop):
    text, used = expand_invocation("/add-tests cover parse_priority", load_skills(shop))
    assert used == "add-tests" and "User request: cover parse_priority" in text and "edge" in text
    assert expand_invocation("/not-a-skill hi", load_skills(shop)) == ("/not-a-skill hi", None)
    agent = make_agent(shop, [FINISH])
    agent.skills = load_skills(shop)
    agent.run("/explain-code how is the cart total computed?")
    assert '<skill name="explain-code">' in user_text(agent)


def test_project_notes_reach_the_model(shop):
    (shop / "AGENTS.md").write_text("# Rules\nMoney uses Decimal. Run tests with python -m pytest -q.\n")
    notes = load_project_notes(shop)
    assert notes.startswith("[AGENTS.md]") and "Decimal" in notes
    agent = make_agent(shop, [FINISH])
    agent.project_notes = notes
    agent.run(TASK)
    assert "Project instructions from the repository owner" in user_text(agent) and "Money uses Decimal" in user_text(agent)


def test_mentions_attach_files_and_count_as_read(shop):
    # no read_file call: the @mention already showed the current file, so the edit is accepted
    agent = make_agent(shop, [FIX, {"tool": "run_tests", "args": {}}, FINISH])
    out = agent.run("In @shop/pricing.py a zero percent discount must keep the price. See also @tests/")
    assert out.status == "verified"
    t = user_text(agent)
    assert "Attached file @shop/pricing.py (lines 1-19 of 19)" in t and "Folder @tests/ contains:" in t
    assert "tests/test_cart.py" in t


def test_plan_mode_is_read_only_and_returns_a_plan(shop):
    agent = make_agent(shop, [READ_PRICING, FIX, {"tool": "finish", "args": {"summary": "1. change pricing.py\n2. add test"}}])
    out = agent.run(TASK, plan=True)
    assert out.status == "planned" and out.summary.startswith("1. change pricing.py")
    assert "percent or DEFAULT" in pricing(shop)                                # the edit was refused
    assert any("Plan mode: you may only" in m["content"] for m in agent.session.data["messages"])
    out2 = agent.follow_up("Go ahead.")                                          # leaving plan mode allows edits
    assert out2.status in ("verified", "no_change", "budget_exhausted")


def test_run_command_permissions(shop):
    asked = []

    def approver(req):
        asked.append(req)
        return "yes" if "pytest" in req.command else "no"
    script = [{"tool": "run_command", "args": {"command": "git status"}},                       # allow-listed: no prompt
              {"tool": "run_command", "args": {"command": "python -m pytest -q tests/test_cart.py"}},  # asks: approved
              {"tool": "run_command", "args": {"command": "python -c print(1)"}},                 # asks: denied
              {"tool": "run_command", "args": {"command": "git push origin main"}},               # refused by policy
              {"tool": "run_command", "args": {"command": "curl http://example.com"}},             # refused by policy
              FINISH]
    agent = make_agent(shop, script, approver=approver)
    agent.run(TASK)
    assert [r.command for r in asked] == ["python -m pytest -q tests/test_cart.py", "python -c print(1)"]
    assert all(isinstance(r, CommandRequest) and r.kind == "command" for r in asked)
    results = [m["content"] for m in agent.session.data["messages"] if m["content"].startswith('<tool_output name="run_command"')]
    assert "exit 0" in results[0] and "branch" in results[0].lower()
    assert "exit 0" in results[1] and "passed" in results[1]
    assert "did NOT allow" in results[2]
    assert "REFUSED" in results[3] and "REFUSED" in results[4]
    assert agent.session.counters["commands_run"] == 2


def test_command_that_changes_files_invalidates_verification(shop):
    agent = make_agent(shop, [READ_PRICING, {"tool": "run_command", "args": {"command": "python -c \"open('shop/new.txt','w').write('x')\""}},
                              FINISH], approver=lambda r: "yes")
    agent.run(TASK)
    msgs = [m["content"] for m in agent.session.data["messages"]]
    assert any("Files changed on disk" in m for m in msgs) and agent.session.data["ws_version"] >= 1


def test_run_json_output(shop, tmp_path, capsys):
    from broucode.cli import main
    script = [READ_PRICING, FIX, {"tool": "run_tests", "args": {}}, FINISH]
    cfg = tmp_path / "c.toml"
    cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = ['
                   + ", ".join("'" + json.dumps(x) + "'" for x in script) + ']\n[runner]\nmode = "local"\n')
    assert main(["--config", str(cfg), "run", "fix it", "--repo", str(shop), "--yes", "--json"]) == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)                       # stdout is pure JSON; progress went to stderr
    assert "[config]" in captured.err
    assert data["status"] == "verified" and "shop/pricing.py" in data["diff"] and data["tests"][-1]["passed"]


def test_phrase_search_falls_back_to_words(shop):
    agent = make_agent(shop, [{"tool": "search_text", "args": {"pattern": "discount calculation"}},
                              {"tool": "search_text", "args": {"pattern": "zzzqqq"}}, FINISH])
    agent.run(TASK)
    res = [m["content"] for m in agent.session.data["messages"] if m["content"].startswith('<tool_output name="search_text"')]
    assert "No exact matches for 'discount calculation'" in res[0] and "shop/pricing.py" in res[0]
    assert "Search for one identifier" in res[1]


def test_edit_for_another_file_gets_a_precise_hint(shop):
    both = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
        {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"},
        {"old": "        if item.discount_percent:\n", "new": "        if item.discount_percent is not None:\n"}]}}
    agent = make_agent(shop, [READ_PRICING, {"tool": "read_file", "args": {"path": "shop/cart.py"}}, both, FINISH])
    agent.run(TASK)
    err = [m["content"] for m in agent.session.data["messages"] if "patch not valid" in m["content"]][0]
    assert "That text is in shop/cart.py, not shop/pricing.py" in err and "two separate propose_patch calls" in err


def test_prove_fix_rejects_tests_that_pass_on_original_code(shop):
    from broucode.agent import Options
    weak_test = {"tool": "propose_patch", "args": {"path": "tests/test_pricing.py", "edits": [
        {"old": "def test_tax():", "new": "def test_still_fine():\n    assert discounted_price(200, 25) == 150\n\n\ndef test_tax():"}]}}
    good_test = {"tool": "propose_patch", "args": {"path": "tests/test_pricing.py", "edits": [
        {"old": "def test_tax():", "new": "def test_zero_keeps_price():\n    assert discounted_price(100, 0) == 100\n\n\ndef test_tax():"}]}}
    script = [READ_PRICING, FIX, {"tool": "read_file", "args": {"path": "tests/test_pricing.py"}}, weak_test,
              {"tool": "run_tests", "args": {}}, FINISH,                               # rejected: test passes on old code
              {"tool": "read_file", "args": {"path": "tests/test_pricing.py"}}, good_test, {"tool": "run_tests", "args": {}}, FINISH]
    agent = make_agent(shop, script, options=Options(prove_fix=True))
    out = agent.run(TASK)
    msgs = [m["content"] for m in agent.session.data["messages"]]
    assert any("also PASS on the original code" in m for m in msgs)
    assert out.status == "verified" and out.counters["model_calls"] == 10


def test_prove_fix_asks_for_a_test_when_none_changed(shop):
    from broucode.agent import Options
    agent = make_agent(shop, [READ_PRICING, FIX, {"tool": "run_tests", "args": {}}, FINISH, FINISH, FINISH],
                       options=Options(prove_fix=True))
    agent.run(TASK)
    assert any("add a regression test that FAILS on the original code" in m["content"] for m in agent.session.data["messages"])


LINE_FIX = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
    {"start_line": "11", "end_line": 11, "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}}


def test_line_range_edit_through_the_agent(shop):
    agent = make_agent(shop, [READ_PRICING, LINE_FIX, {"tool": "run_tests", "args": {}}, FINISH])
    assert agent.run(TASK).status == "verified" and "if percent is None:" in pricing(shop)


def test_line_range_edit_in_blocks_mode(shop):
    from tests.test_agent_integration import Options
    header = '{"tool": "propose_patch", "args": {"path": "shop/pricing.py", "start_line": 11, "end_line": 11}}'
    block = "<<<<<<< SEARCH\n=======\n    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n>>>>>>> REPLACE\n"
    agent = make_agent(shop, [READ_PRICING, header, block, {"tool": "run_tests", "args": {}}, FINISH],
                       options=Options(edit_format="blocks", line_edits=True))
    out = agent.run(TASK)
    assert out.status == "verified" and "start_line" in agent.session.data["messages"][0]["content"]


def test_line_numbers_must_come_from_a_read_of_the_current_version(shop):
    second = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
        {"start_line": 1, "end_line": 1, "new": '"""Price helpers."""  # stale line numbers\n'}]}}  # file moved on after LINE_FIX
    reread = {"tool": "read_file", "args": {"path": "shop/pricing.py"}}
    agent = make_agent(shop, [READ_PRICING, LINE_FIX, second, reread, second, FINISH])
    agent.run(TASK)
    errs = [m["content"] for m in agent.session.data["messages"] if "not from your latest read" in m["content"]]
    assert len(errs) == 1 and "# stale line numbers" in pricing(shop)                           # refused, then accepted after re-read


def test_asking_for_a_regression_test_enforces_fail_to_pass(shop):
    # no prove_fix option: the request itself asks for a regression test, so a fix without one is not "done"
    script = [READ_PRICING, FIX, {"tool": "run_tests", "args": {}}, FINISH, FINISH, FINISH]
    out = make_agent(shop, script).run(TASK)
    assert out.status == "verified" and any(u.startswith("fix not proven by a failing test") for u in out.unresolved)


def test_after_edit_hooks_format_the_file_and_report_lint_errors(shop):
    fmt = "python -c \"import sys; open(sys.argv[1], 'a').write('# formatted\\n')\" {path}"
    lint = "python -c \"import sys; print('E501 line too long in ' + sys.argv[1]); sys.exit(1)\" {path}"
    agent = make_agent(shop, [READ_PRICING, FIX, FINISH])
    agent.after_edit = [fmt, lint]
    agent.run(TASK)
    res = [m["content"] for m in agent.session.data["messages"] if m["content"].startswith('<tool_output name="propose_patch"')][0]
    assert "E501 line too long in shop/pricing.py" in res and "A hook rewrote shop/pricing.py" in res
    assert pricing(shop).endswith("# formatted\n")
    assert agent.undo(0)["restored"] == ["shop/pricing.py"] and "percent or DEFAULT" in pricing(shop)   # still undoable


def test_running_tests_on_a_source_file_points_to_its_tests(shop):
    agent = make_agent(shop, [{"tool": "run_tests", "args": {"target": "shop/pricing.py"}}, FINISH])
    agent.run(TASK)
    out = [m["content"] for m in agent.session.data["messages"] if m["content"].startswith('<tool_output name="run_tests"')][0]
    assert "No tests were collected from shop/pricing.py" in out and "tests/test_pricing.py" in out
    assert agent.session.counters["repairs"] == 0                       # not counted as a failed repair
