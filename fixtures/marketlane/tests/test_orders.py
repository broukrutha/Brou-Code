import pytest

from marketlane.coupons import Coupon
from marketlane.orders import Orders


def test_checkout_totals(cat, cart):
    """Checkout totals subtotal - discount + shipping + 8% tax on the discounted subtotal, rounded half up."""
    cart.add("D1")
    order = Orders(cat).checkout(cart, today=1)
    assert (order.subtotal, order.discount, order.shipping, order.tax) == (1999, 0, 599, 160)
    assert order.total == 1999 + 599 + 160


def test_checkout_with_coupon_and_prime(cat, cart):
    """Coupons reduce the taxed amount; Prime makes standard shipping free."""
    cart.add("B2")
    order = Orders(cat).checkout(cart, today=1, coupon=Coupon("TEN", "percent", 10), prime=True)
    assert order.discount == 900 and order.shipping == 0
    assert order.tax == 648 and order.total == 8999 - 900 + 648


def test_freeship_coupon(cat, cart):
    """A free-shipping coupon removes the shipping charge."""
    cart.add("D1")
    assert Orders(cat).checkout(cart, 1, coupon=Coupon("SHIP", "freeship")).shipping == 0


def test_checkout_takes_stock_and_empties_cart(cat, cart):
    """Checkout reduces stock, counts sales, marks single-use coupons used, and empties the cart."""
    cart.add("C1", 2)
    c = Coupon("ONCE", "fixed", 100, single_use=True)
    Orders(cat).checkout(cart, 1, coupon=c)
    assert cat.get("C1").stock == 1 and cat.get("C1").sold == 2 and c.used and cart.items == {}


def test_checkout_errors(cat, cart):
    """An empty cart cannot be checked out; neither can a cart whose stock has run out."""
    orders = Orders(cat)
    with pytest.raises(ValueError):
        orders.checkout(cart, 1)
    cart.add("C1", 3)
    cat.get("C1").stock = 2
    with pytest.raises(ValueError):
        orders.checkout(cart, 1)


def test_status_flow(cat, cart):
    """Orders go placed -> shipped -> delivered, then cannot advance further."""
    cart.add("D1")
    orders = Orders(cat)
    o = orders.checkout(cart, 1)
    assert orders.advance(o.id) == "shipped" and orders.advance(o.id) == "delivered"
    with pytest.raises(ValueError):
        orders.advance(o.id)
    assert o.history == ["placed", "shipped"]


def test_cancel_window_and_restock(cat, cart):
    """Placed orders can be cancelled within 1 day for a full refund; stock and sales are restored."""
    cart.add("C1", 2)
    orders = Orders(cat)
    o = orders.checkout(cart, 10)
    assert orders.cancel(o.id, 11) == o.total
    assert cat.get("C1").stock == 3 and cat.get("C1").sold == 0 and o.status == "cancelled"


def test_cancel_rules(cat, cart):
    """Shipped orders and orders older than 1 day cannot be cancelled."""
    orders = Orders(cat)
    cart.add("D1")
    late = orders.checkout(cart, 1)
    with pytest.raises(ValueError):
        orders.cancel(late.id, 3)
    cart.add("D1")
    shipped = orders.checkout(cart, 1)
    orders.advance(shipped.id)
    with pytest.raises(ValueError):
        orders.cancel(shipped.id, 1)


def test_revenue_excludes_cancelled(cat, cart):
    """Revenue sums every order except cancelled ones."""
    orders = Orders(cat)
    cart.add("D1")
    a = orders.checkout(cart, 1)
    cart.add("B1")
    b = orders.checkout(cart, 1)
    orders.cancel(a.id, 1)
    assert orders.revenue() == b.total
