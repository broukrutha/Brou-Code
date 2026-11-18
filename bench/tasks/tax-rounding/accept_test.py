import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from shop.pricing import compute_tax

def test_half_up():
    assert compute_tax(0.125, 1) == 0.13
    assert compute_tax(2.675, 1) == 2.68
    assert compute_tax(1.005, 1) == 1.01

def test_regular_values():
    assert compute_tax(100, 0.2) == 20
    assert compute_tax(10, 0.075) == 0.75
