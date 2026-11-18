"""Integration tests of the control loop with a deterministic scripted provider (no model).

These verify controller behaviour (states, permissions, budgets, persistence), not model quality.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from codeagent.agent import Agent, Budgets, Options
from codeagent.providers import ScriptedProvider
from codeagent.runner import Runner
from codeagent.session import Session
from codeagent.workspace import Workspace

TEST_CMD = ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "{target}"]
TASK = "Fix the discount calculation so a zero-percent discount preserves the original price. Add a regression test."

READ_PRICING = {"tool": "read_file", "args": {"path": "shop/pricing.py"}}
# Superficially plausible: makes 0% work but breaks the default promo (percent=None).
BAD_PATCH = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
    {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n",
     "new": "    if not percent:\n        return price\n"}]}}
REPAIR = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
    {"old": "    if not percent:\n        return price\n",
     "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}}
CART_FIX = {"tool": "propose_patch", "args": {"path": "shop/cart.py", "edits": [
    {"old": "        if item.discount_percent:\n", "new": "        if item.discount_percent is not None:\n"}]}}
ADD_TEST = {"tool": "propose_patch", "args": {"path": "tests/test_pricing.py", "edits": [
    {"old": "def test_tax():", "new": "def test_zero_percent_keeps_price():\n    assert discounted_price(100, 0) == 100\n\n\ndef test_tax():"}]}}


def make_agent(repo: Path, script, approver=lambda p: "yes", budgets=None, options=None, session=None):
    ws = Workspace(repo)
    session = session or Session.create(str(repo), TASK)
    log = []
    agent = Agent(ws, ScriptedProvider(script), Runner(ws, TEST_CMD, mode="local", timeout_s=60), session,
                  approver, budgets or Budgets(), options or Options(), ui=log.append)
    agent.log = log
    return agent


def pricing(repo):
    return (repo / "shop" / "pricing.py").read_text()


def test_failing_test_then_successful_repair(shop):
    script = [
        {"tool": "search_text", "args": {"pattern": "discount"}},
        READ_PRICING, BAD_PATCH,
        {"tool": "run_tests", "args": {"target": "tests/test_pricing.py"}},   # fails: default promo broken
        READ_PRICING, REPAIR,
        {"tool": "read_file", "args": {"path": "shop/cart.py"}}, CART_FIX,
        {"tool": "read_file", "args": {"path": "tests/test_pricing.py"}}, ADD_TEST,
        {"tool": "run_tests", "args": {"target": "tests/test_pricing.py"}},
        {"tool": "finish", "args": {"summary": "fixed"}},
    ]
    agent = make_agent(shop, script, options=Options(failure_excerpt="structured"))
    out = agent.run(TASK)
    assert out.status == "verified", out.stop_reason
    # the failure excerpt fed back to the model names the broken test and the assertion
    fed_back = [m["content"] for m in agent.session.data["messages"] if "exit code 1" in m.get("content", "")]
    assert fed_back and "test_default_promo_applies_when_percent_omitted" in fed_back[0]
    assert out.counters["repairs"] == 1
    # controller ran the full suite itself before accepting finish
    assert out.tests[-1]["by"] == "controller" and out.tests[-1]["exit_code"] == 0
    assert "+    if percent is None:" in out.diff and "shop/cart.py" in out.diff
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=shop, capture_output=True)
    assert r.returncode == 0


def test_malformed_model_output_is_reported_and_bounded(shop):
    script = ["I think we should look at pricing", "{not json", '```json\n{"tool": "nope", "args": {}}\n```',
              {"tool": "read_file", "args": {"path": 5}}]
    out = make_agent(shop, script, budgets=Budgets(max_consecutive_format_errors=4)).run(TASK)
    assert out.status == "failed" and "invalid actions" in out.stop_reason
    assert out.counters["format_errors"] == 4
    assert out.diff == ""


def test_malformed_then_recovers(shop):
    script = ["garbage", '<tool_call>{"name": "read_file", "arguments": {"path": "shop/pricing.py"}}</tool_call>',
              {"tool": "finish", "args": {"summary": "nothing"}}]
    out = make_agent(shop, script).run(TASK)
    assert out.counters["format_errors"] == 1 and out.counters["tool_calls"] == 2
    assert out.status == "no_change"


def test_stale_patch_user_edit_during_approval(shop):
    def approver(patch):  # user edits the same file while the diff is on screen
        f = shop / "shop" / "pricing.py"
        f.write_text(f.read_text() + "\n# edited by user during review\n")
        return "yes"
    out = make_agent(shop, [READ_PRICING, REPAIR | {"args": {"path": "shop/pricing.py", "edits": [
        {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    percent = DEFAULT_PROMO_PERCENT if percent is None else percent\n"}]}},
        {"tool": "finish", "args": {"summary": "x"}}], approver=approver).run(TASK)
    text = pricing(shop)
    assert "# edited by user during review" in text and "percent or DEFAULT" in text  # user edit kept, patch not applied
    assert out.status == "no_change"


def test_unrelated_dirty_files_are_preserved_and_excluded_from_diff(shop):
    (shop / "README.md").write_text("# my local notes\n")                       # unrelated dirty file
    f = shop / "shop" / "pricing.py"
    f.write_text(f.read_text().replace('"""Price helpers."""', '"""Price helpers (user WIP)."""'))  # dirty, same file
    script = [READ_PRICING, REPAIR | {"args": {"path": "shop/pricing.py", "edits": [
        {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}},
        {"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "x"}}]
    agent = make_agent(shop, script)
    out = agent.run(TASK)
    assert out.status == "verified"
    assert (shop / "README.md").read_text() == "# my local notes\n"
    assert "user WIP" in pricing(shop)
    assert "README" not in out.diff
    assert not any(l.startswith(("+", "-")) and "user WIP" in l for l in out.diff.splitlines())
    assert any("README.md" in s for s in agent.session.data["initial_git_status"])


def test_cancel_at_approval_then_resume_reasks(shop):
    script = [READ_PRICING, REPAIR | {"args": BAD_PATCH["args"]}]
    agent = make_agent(shop, script, approver=lambda p: "quit")
    out = agent.run(TASK)
    assert out.status == "cancelled"
    assert "percent or DEFAULT" in pricing(shop)  # nothing written
    sess = Session.load(out.session_id)
    assert sess.data["status"] == "cancelled"
    # resume: the controller re-validates and continues with the model
    resumed = make_agent(shop, [{"tool": "finish", "args": {"summary": "stop"}}], session=sess)
    out2 = resumed.resume()
    assert out2.status == "no_change"


def test_crash_after_write_does_not_double_apply(shop):
    insert = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
        {"old": "DEFAULT_PROMO_PERCENT = 10\n", "new": "DEFAULT_PROMO_PERCENT = 10\nMAX_PERCENT = 100\n"}]}}
    agent = make_agent(shop, [READ_PRICING, insert])
    # Simulate a crash right after the bytes hit the disk but before the journal says "applied".
    real_apply = agent.ws.apply_patch

    def crash_after_write(patch):
        real_apply(patch)
        raise SystemExit("simulated crash")
    agent.ws.apply_patch = crash_after_write
    with pytest.raises(SystemExit):
        agent.run(TASK)
    sid = agent.session.id
    sess = Session.load(sid)
    assert sess.data["patches"][0]["status"] == "applying" and sess.data["state"] == "APPLY"
    resumed = make_agent(shop, [{"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "ok"}}], session=sess)
    out = resumed.resume()
    assert pricing(shop).count("MAX_PERCENT = 100") == 1
    assert out.status == "verified"
    assert any("already written" in m["content"] for m in sess.data["messages"] if m["role"] == "user")


def test_resume_detects_external_change_and_requires_reread(shop):
    agent = make_agent(shop, [READ_PRICING, {"tool": "search_text", "args": {"pattern": "x"}}],
                       budgets=Budgets(max_model_calls=2))
    out = agent.run(TASK)
    assert out.status == "budget_exhausted"
    f = shop / "shop" / "pricing.py"
    f.write_text(f.read_text() + "\n# changed while away\n")
    sess = Session.load(out.session_id)
    edit_without_reread = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
        {"old": "DEFAULT_PROMO_PERCENT = 10", "new": "DEFAULT_PROMO_PERCENT = 11"}]}}
    resumed = make_agent(shop, [edit_without_reread, {"tool": "finish", "args": {"summary": "x"}}], session=sess,
                         budgets=Budgets(max_model_calls=10))
    out2 = resumed.resume()
    msgs = [m["content"] for m in sess.data["messages"]]
    assert any("changed outside the agent" in m and "shop/pricing.py" in m for m in msgs)
    assert any("read shop/pricing.py (current version) before editing" in m for m in msgs)
    assert "DEFAULT_PROMO_PERCENT = 10" in f.read_text() and out2.status == "no_change"


def test_repeated_ineffective_action_stops(shop):
    same = {"tool": "search_text", "args": {"pattern": "discount"}}
    out = make_agent(shop, [same, same, same, same]).run(TASK)
    assert out.status == "repeated_action"


def test_budget_exhaustion(shop):
    script = [{"tool": "search_text", "args": {"pattern": f"p{i}"}} for i in range(10)]
    out = make_agent(shop, script, budgets=Budgets(max_model_calls=3)).run(TASK)
    assert out.status == "budget_exhausted" and out.counters["model_calls"] == 3


def test_finish_requires_passing_suite_from_runner(shop):
    # Model claims success after a patch that breaks the default promo; it never runs tests.
    script = [READ_PRICING, BAD_PATCH, {"tool": "finish", "args": {"summary": "all tests pass!"}},
              {"tool": "finish", "args": {"summary": "really"}}]
    out = make_agent(shop, script, budgets=Budgets(max_model_calls=4)).run(TASK)
    assert out.status != "verified"
    assert all(t["by"] == "controller" and t["exit_code"] != 0 for t in out.tests)
    assert out.unresolved


def test_rejected_patch_is_not_written(shop):
    out = make_agent(shop, [READ_PRICING, REPAIR | {"args": BAD_PATCH["args"]}, {"tool": "finish", "args": {"summary": "x"}}],
                     approver=lambda p: "no").run(TASK)
    assert "percent or DEFAULT" in pricing(shop) and out.counters["patches_rejected"] == 1


def test_edit_requires_prior_read(shop):
    out = make_agent(shop, [BAD_PATCH, {"tool": "finish", "args": {"summary": "x"}}]).run(TASK)
    assert "percent or DEFAULT" in pricing(shop) and out.counters["patch_errors"] == 1


def test_trace_and_state_written(shop):
    agent = make_agent(shop, [READ_PRICING, {"tool": "finish", "args": {"summary": "x"}}])
    out = agent.run(TASK)
    events = [json.loads(l)["event"] for l in (agent.session.dir / "trace.jsonl").read_text().splitlines()]
    assert events[0] == "inspect" and "model" in events and events[-1] == "finish"
    assert json.loads((agent.session.dir / "state.json").read_text())["status"] == out.status


def test_dedup_reads_option(shop):
    script = [READ_PRICING, READ_PRICING, {"tool": "finish", "args": {"summary": "x"}}]
    agent = make_agent(shop, script, options=Options(dedup_reads=True))
    agent.run(TASK)
    tool_msgs = [m["content"] for m in agent.session.data["messages"] if m["content"].startswith("<tool_output name=\"read_file\"")]
    assert "def discounted_price" in tool_msgs[0] and "unchanged" in tool_msgs[1]
    assert agent.session.counters["repeated_reads"] == 1


def test_blocks_edit_format_end_to_end(shop):
    patch = ('{"tool": "propose_patch", "args": {"path": "shop/pricing.py"}}\n<<<<<<< SEARCH\n'
             '    percent = percent or DEFAULT_PROMO_PERCENT\n=======\n'
             '    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n>>>>>>> REPLACE\n')
    agent = make_agent(shop, [READ_PRICING, patch, {"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "x"}}],
                       options=Options(edit_format="blocks"))
    out = agent.run(TASK)
    assert out.status == "verified" and "SEARCH/REPLACE" in agent.session.data["messages"][0]["content"]


def test_blocks_two_step_header_then_blocks(shop):
    header = '{"tool": "propose_patch", "args": {"path": "shop/pricing.py"}}'
    blocks = ('<<<<<<< SEARCH\n    percent = percent or DEFAULT_PROMO_PERCENT\n=======\n'
              '    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n>>>>>>> REPLACE\n')
    agent = make_agent(shop, [READ_PRICING, header, blocks, {"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "x"}}],
                       options=Options(edit_format="blocks"))
    out = agent.run(TASK)
    assert out.status == "verified" and out.counters["format_errors"] == 0
    assert any("Header received" in m["content"] for m in agent.session.data["messages"])


def test_requested_test_check_rejects_first_finish(shop):
    fix = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
        {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}}
    script = [READ_PRICING, fix, {"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "x"}},
              {"tool": "read_file", "args": {"path": "tests/test_pricing.py"}}, ADD_TEST,
              {"tool": "run_tests", "args": {}}, {"tool": "finish", "args": {"summary": "x"}}]
    agent = make_agent(shop, script, options=Options(check_requested_tests=True, impact_hints=True))
    out = agent.run(TASK)
    msgs = [m["content"] for m in agent.session.data["messages"]]
    assert any("no test file was changed" in m for m in msgs)
    assert any("Other references" in m and "shop/cart.py" in m for m in msgs)  # call-site hint
    assert out.status == "verified" and "tests/test_pricing.py" in out.diff
