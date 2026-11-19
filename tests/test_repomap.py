"""The repository map: outlines per language, ranking by the task's words, and the size budget."""
from broucode.repomap import outline, repo_map, words
from broucode.workspace import Workspace
from tests.test_agent_integration import TASK, make_agent


def test_words_split_identifiers_and_drop_filler():
    assert words("Fix discountedPrice and the cart_total") == {"discounted", "price", "cart", "total"}


def test_outline_python_js_java():
    py = outline("m.py", "import x\n\nclass Cart(Base):\n    def add(self, i): ...\n    def total(self): ...\n\ndef helper(a, b=1):\n    pass\n")
    assert py == ["L3 class Cart(Base): add, total", "L7 def helper(a, b=1)"]
    js = outline("a.ts", "export async function load(id: string) {\n}\nexport default class Store {\n}\n")
    assert js == ["L1 export async function load(id: string)", "L3 export default class Store"]
    java = outline("A.java", "public class A {\n    public static int sum(int a, int b) {\n")
    assert java[0].startswith("L1 public class A") and "sum(int a, int b)" in java[1]
    assert outline("bad.py", "def (:\n") == []


def test_map_ranks_the_related_code_first_and_fits_the_budget(shop):
    m = repo_map(Workspace(shop), "a zero-percent discount should keep the price", budget_chars=300)
    assert m.splitlines()[0] == "shop/pricing.py" and "L6 def discounted_price(price, percent=None)" in m
    assert len(m) <= 300


def test_map_reaches_the_model(shop):
    agent = make_agent(shop, [{"tool": "finish", "args": {"summary": "x"}}])
    agent.run(TASK)
    first = agent.session.data["messages"][1]["content"]
    assert "Repository map" in first and "L6 def discounted_price(price, percent=None)" in first
