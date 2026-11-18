import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from shop.pricing import discounted_price
from shop.cart import Cart, Item

def test_zero_percent_keeps_price():
    assert discounted_price(100, 0) == 100
    assert discounted_price(19.99, 0.0) == 19.99

def test_default_promo_still_applies():
    assert discounted_price(100) == 90
    assert discounted_price(100, None) == 90

def test_cart_zero_percent_item():
    c = Cart(); c.add(Item("x", 10.0, qty=2, discount_percent=0))
    assert c.total() == 20.0

def test_cart_default_promo_unchanged():
    c = Cart(); c.add(Item("pen", 10.0, qty=3))
    assert c.total() == 27.0

def test_regression_test_added():
    import subprocess
    out = subprocess.run(["git", "diff", "--name-only", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout
    new = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=REPO, capture_output=True, text=True).stdout
    assert any(p.startswith("tests/") for p in (out + new).split())
