"""Project mode (plan -> verified milestones) and relevance-ranked skills in the prompt."""
from broucode.project import parse_milestones, run_project
from broucode.skills import load_skills, skills_prompt
from tests.test_agent_integration import make_agent

PLAN = "Here is the plan:\n1. Add a Wishlist class in shop/wishlist.py with add and items\n2. Add a remove method with tests\n"
CREATE = {"tool": "propose_patch", "args": {"path": "shop/wishlist.py", "create": True, "edits": [{"old": "", "new":
          "class Wishlist:\n    def __init__(self):\n        self.skus = []\n\n    def add(self, sku):\n        if sku not in self.skus:\n            self.skus.append(sku)\n\n    def items(self):\n        return list(self.skus)\n"}]}}
TEST1 = {"tool": "propose_patch", "args": {"path": "tests/test_wishlist.py", "create": True, "edits": [{"old": "", "new":
         "from shop.wishlist import Wishlist\n\n\ndef test_add_once():\n    w = Wishlist()\n    w.add('A')\n    w.add('A')\n    assert w.items() == ['A']\n"}]}}
REMOVE = {"tool": "propose_patch", "args": {"path": "shop/wishlist.py", "edits": [{"old": "    def items(self):", "new":
          "    def remove(self, sku):\n        self.skus.remove(sku)\n\n    def items(self):"}]}}
TESTS = {"tool": "run_tests", "args": {}}


def test_parse_milestones():
    assert parse_milestones(PLAN) == ["Add a Wishlist class in shop/wishlist.py with add and items", "Add a remove method with tests"]
    assert parse_milestones("- one thing\n* two things\n3) three things") == ["one thing", "two things", "three things"]
    assert parse_milestones("just do it") == ["just do it"]


def test_build_runs_milestones_until_done(shop):
    script = [{"tool": "list_files", "args": {}}, {"tool": "finish", "args": {"summary": PLAN}},       # plan (read-only)
              CREATE, TEST1, TESTS, {"tool": "finish", "args": {"summary": "wishlist works"}},           # milestone 1
              {"tool": "read_file", "args": {"path": "shop/wishlist.py"}}, REMOVE, TESTS,
              {"tool": "finish", "args": {"summary": "remove works"}}]                                 # milestone 2
    agent = make_agent(shop, script)
    agent.skills = load_skills(shop)
    log = []
    result = run_project(agent, "a wishlist for the shop", emit=log.append)
    assert result["status"] == "verified" and result["completed"] == 2
    assert [s for _, s in result["results"]] == ["verified", "verified"]
    assert "def remove" in (shop / "shop" / "wishlist.py").read_text()
    plan_md = (agent.session.dir / "PLAN.md").read_text()
    assert "- [x] 1." in plan_md and "- [x] 2." in plan_md
    assert '<skill name="build-app">' in agent.session.data["messages"][1]["content"]   # planned with the skill


def test_build_stops_at_first_unverified_milestone(shop):
    broken = {"tool": "propose_patch", "args": {"path": "shop/pricing.py", "edits": [{"old": "DEFAULT_PROMO_PERCENT = 10",
              "new": "DEFAULT_PROMO_PERCENT = 11"}]}}
    script = [{"tool": "finish", "args": {"summary": PLAN}},
              {"tool": "read_file", "args": {"path": "shop/pricing.py"}}, broken, {"tool": "finish", "args": {"summary": "x"}},
              {"tool": "finish", "args": {"summary": "x"}}, {"tool": "finish", "args": {"summary": "x"}},
              {"tool": "finish", "args": {"summary": "x"}}, {"tool": "finish", "args": {"summary": "x"}}]
    agent = make_agent(shop, script)
    from broucode.agent import Budgets
    agent.budgets = Budgets(max_model_calls=6, max_repairs=0)
    result = run_project(agent, "something", emit=lambda m: None)
    assert result["status"] == "partial" and len(result["results"]) == 1
    assert "- [!] 1." in (agent.session.dir / "PLAN.md").read_text()


def test_skills_prompt_ranks_relevant_skills_and_lists_the_rest(shop):
    skills = load_skills(shop)
    text = skills_prompt(skills, "the failing tests in the java maven project", limit=3)
    described = [l for l in text.splitlines() if l.startswith("- ")]
    assert len(described) == 3 and any("java-maven-junit" in l for l in described)
    assert "Other skills:" in text and "web-performance" in text   # still discoverable by name
