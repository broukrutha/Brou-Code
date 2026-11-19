import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

import pytest
from shop.cart import Cart, Item

def test_remove():
    c = Cart(); c.add(Item("a", 1.0, discount_percent=50)); c.add(Item("b", 2.0, discount_percent=50))
    c.remove("a")
    assert [i.name for i in c.items] == ["b"]

def test_remove_missing():
    with pytest.raises(KeyError):
        Cart().remove("zzz")
