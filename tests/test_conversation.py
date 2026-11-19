"""Follow-ups, undo, handoff file, cost accounting, and the interactive `broucode` mode."""
import builtins

from broucode.agent import Budgets, Options
from broucode.providers import OpenAICompatProvider
from broucode.session import Session
from tests.test_agent_integration import ADD_TEST, CART_FIX, READ_PRICING, TASK, make_agent, pricing

FIX = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [
    {"old": "    percent = percent or DEFAULT_PROMO_PERCENT\n", "new": "    if percent is None:\n        percent = DEFAULT_PROMO_PERCENT\n"}]}}
FINISH = {"tool": "finish", "args": {"summary": "done"}}
TESTS = {"tool": "run_tests", "args": {}}


def test_follow_up_continues_same_session_with_fresh_budget(shop):
    script = [READ_PRICING, FIX, TESTS, FINISH,                                    # turn 1
              {"tool": "read_file", "args": {"path": "shop/cart.py"}}, CART_FIX, TESTS, FINISH]  # turn 2
    task = "Fix the discount calculation so a zero-percent discount preserves the original price."
    agent = make_agent(shop, script, budgets=Budgets(max_model_calls=4), session=Session.create(str(shop), task))
    first = agent.run(task)
    assert first.status == "verified" and "shop/cart.py" not in first.diff
    second = agent.follow_up("Also fix the cart: a 0% item must keep its price.")
    assert second.status == "verified", second.stop_reason              # 4 more calls allowed in the new turn
    assert "shop/pricing.py" in second.diff and "shop/cart.py" in second.diff  # one cumulative session diff
    msgs = [m["content"] for m in agent.session.data["messages"]]
    assert any(m.startswith("Follow-up request from the user: Also fix the cart") for m in msgs)
    assert agent.session.data["turns"] == ["Also fix the cart: a 0% item must keep its price."]


def test_undo_restores_originals_and_keeps_user_edits(shop):
    agent = make_agent(shop, [READ_PRICING, FIX, {"tool": "read_file", "args": {"path": "shop/cart.py"}}, CART_FIX,
                              {"tool": "read_file", "args": {"path": "tests/test_pricing.py"}}, ADD_TEST, TESTS, FINISH])
    before_pricing = pricing(shop)
    before_test = (shop / "tests" / "test_pricing.py").read_text()
    assert agent.run(TASK).status == "verified"
    cart = shop / "shop" / "cart.py"
    cart.write_text(cart.read_text() + "\n# my own edit after the agent\n")          # user touches one file
    r = agent.undo()
    assert sorted(r["restored"]) == ["shop/pricing.py", "tests/test_pricing.py"] and r["skipped"] == ["shop/cart.py"]
    assert pricing(shop) == before_pricing and (shop / "tests" / "test_pricing.py").read_text() == before_test
    assert "# my own edit after the agent" in cart.read_text()                       # never overwritten
    assert agent.session.data["last_full_pass_version"] is None                      # verification invalidated


def test_undo_removes_files_the_session_created(shop):
    new_test = {"tool": "propose_patch", "args": {"path": "tests/test_zero.py", "create": True,
                                                  "edits": [{"old": "", "new": "def test_x():\n    assert True\n"}]}}
    agent = make_agent(shop, [new_test, TESTS, FINISH])
    agent.run(TASK)
    assert (shop / "tests" / "test_zero.py").exists()
    assert agent.undo()["restored"] == ["tests/test_zero.py"]
    assert not (shop / "tests" / "test_zero.py").exists()


def test_handoff_file_written(shop):
    agent = make_agent(shop, [READ_PRICING, FIX, TESTS, FINISH])
    agent.run(TASK)
    text = (agent.session.dir / "handoff.md").read_text()
    assert "**Status:** verified" in text and "shop/pricing.py" in text and "broucode resume" in text
    assert "+    if percent is None:" in text


def test_cost_from_endpoint_or_configured_prices():
    p = OpenAICompatProvider("http://127.0.0.1:1/v1", "m", price_input_per_mtok=0.2, price_output_per_mtok=0.8)
    assert p.prices == (0.2, 0.8)
    # the formula used when the endpoint reports no cost: 1M input + 1M output tokens
    assert abs((1_000_000 * p.prices[0] + 1_000_000 * p.prices[1]) / 1e6 - 1.0) < 1e-9


def test_interactive_mode_runs_follow_ups_and_undo(shop, tmp_path, monkeypatch, capsys):
    import json
    from broucode.cli import main
    script = [READ_PRICING, FIX, TESTS, FINISH, FINISH]
    cfg = tmp_path / "c.toml"
    cfg.write_text('default_profile = "s"\n[profiles.s]\nkind = "scripted"\nscript = ['
                   + ", ".join("'" + json.dumps(x) + "'" for x in script) + ']\n[runner]\nmode = "local"\n[approval]\nedits = "auto"\n')
    lines = iter(["/diff", "fix zero discount", "/diff", "anything else?", "/undo", "/exit"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(lines))
    assert main(["--config", str(cfg), "chat", "--repo", str(shop)]) == 0
    out = capsys.readouterr().out
    assert "nothing changed yet" in out and "RESULT: VERIFIED" in out and "+    if percent is None:" in out
    assert "[undo] restored: shop/pricing.py" in out and "percent or DEFAULT" in pricing(shop)


def test_rewind_to_before_a_message_keeps_earlier_work(shop):
    script = [READ_PRICING, FIX, TESTS, FINISH,
              {"tool": "read_file", "args": {"path": "shop/cart.py"}}, CART_FIX, TESTS, FINISH]
    task = "Fix the discount calculation so a zero-percent discount preserves the original price."
    agent = make_agent(shop, script, session=Session.create(str(shop), task))
    agent.run(task)
    agent.follow_up("Also fix the cart.")
    cart = (shop / "shop" / "cart.py").read_text()
    assert "is not None" in cart and "if percent is None" in pricing(shop)
    r = agent.undo(1)                                                     # back to just before "Also fix the cart."
    assert r == {"restored": ["shop/cart.py"], "skipped": []}
    assert "is not None" not in (shop / "shop" / "cart.py").read_text() and "if percent is None" in pricing(shop)
    (shop / "shop" / "pricing.py").write_text(pricing(shop) + "# mine\n")  # the user edits after BrouCode
    assert agent.undo(0) == {"restored": [], "skipped": ["shop/pricing.py"]}   # never overwrites your edits
