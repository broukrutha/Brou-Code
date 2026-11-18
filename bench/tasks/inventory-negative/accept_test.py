import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

import pytest
from shop.inventory import Inventory, InsufficientStock

def test_over_removal_raises_and_keeps_stock():
    inv = Inventory(); inv.add_stock("A", 2)
    with pytest.raises(InsufficientStock):
        inv.remove_stock("A", 3)
    assert inv.available("A") == 2

def test_unknown_sku_raises():
    with pytest.raises(InsufficientStock):
        Inventory().remove_stock("nope", 1)

def test_exact_removal_ok():
    inv = Inventory(); inv.add_stock("A", 2); inv.remove_stock("A", 2)
    assert inv.available("A") == 0
