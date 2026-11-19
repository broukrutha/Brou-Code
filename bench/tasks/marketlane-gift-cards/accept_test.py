import os, sys
sys.path.insert(0, os.environ["BROUCODE_REPO"])
REPO = os.environ["BROUCODE_REPO"]

import pytest
from marketlane.catalog import Catalog
from marketlane.cart import Cart
from marketlane.orders import Orders
from marketlane.giftcards import GiftCard

def setup():
    c = Catalog(); c.add("D1", "Desk Lamp", 1999, "home", stock=5)
    cart = Cart(c); cart.add("D1"); return c, cart, Orders(c)

def test_partial_payment():
    c, cart, orders = setup(); g = GiftCard("G1", 1000)
    o = orders.checkout(cart, 1, gift_card=g)
    assert o.gift_card_paid == 1000 and o.amount_due == o.total - 1000 and g.balance == 0

def test_card_covers_everything():
    c, cart, orders = setup(); g = GiftCard("G2", 10_000)
    o = orders.checkout(cart, 1, gift_card=g)
    assert o.amount_due == 0 and g.balance == 10_000 - o.total

def test_no_card_and_cancel_refunds_card():
    c, cart, orders = setup()
    o = orders.checkout(cart, 1); assert o.gift_card_paid == 0 and o.amount_due == o.total
    cart.add("D1"); g = GiftCard("G3", 500)
    o2 = orders.checkout(cart, 1, gift_card=g); orders.cancel(o2.id, 1)
    assert g.balance == 500

def test_negative_balance_rejected():
    with pytest.raises(ValueError):
        GiftCard("BAD", -1)
