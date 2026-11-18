"""Checkout and order lifecycle."""
from dataclasses import dataclass, field

from . import coupons as coupon_rules
from . import shipping
from .money import percent_of

TAX_PERCENT = 8


@dataclass
class Order:
    id: int
    lines: dict
    subtotal: int
    discount: int
    shipping: int
    tax: int
    total: int
    day: int
    status: str = "placed"
    history: list = field(default_factory=list)


class Orders:
    def __init__(self, catalog):
        self.catalog = catalog
        self.orders = {}

    def checkout(self, cart, today, speed="standard", coupon=None, prime=False):
        """Price the cart, take stock, empty the cart. Tax is 8% of (subtotal - discount), rounded half up."""
        if not cart.items:
            raise ValueError("cart is empty")
        for sku, qty in cart.items.items():
            if self.catalog.get(sku).stock < qty:
                raise ValueError(f"not enough stock for {sku}")
        subtotal = cart.subtotal()
        disc = coupon_rules.discount(cart, coupon, today) if coupon else 0
        ship = shipping.cost(subtotal, cart.weight(), speed, prime)
        if coupon is not None and coupon.kind == "freeship":
            ship = 0
        tax = percent_of(subtotal - disc, TAX_PERCENT)
        order = Order(len(self.orders) + 1, dict(cart.items), subtotal, disc, ship, tax,
                      subtotal - disc + ship + tax, today)
        for sku, qty in cart.items.items():
            p = self.catalog.get(sku)
            p.stock -= qty
            p.sold += qty
        if coupon is not None and coupon.single_use:
            coupon.used = True
        cart.items.clear()
        self.orders[order.id] = order
        return order

    def advance(self, order_id):
        """placed -> shipped -> delivered."""
        order = self.orders[order_id]
        nxt = {"placed": "shipped", "shipped": "delivered"}.get(order.status)
        if nxt is None:
            raise ValueError(f"cannot advance a {order.status} order")
        order.history.append(order.status)
        order.status = nxt
        return nxt

    def cancel(self, order_id, today):
        """Only placed orders can be cancelled, within 1 day of ordering; stock comes back. Returns the refund."""
        order = self.orders[order_id]
        if order.status != "placed":
            raise ValueError("only placed orders can be cancelled")
        if today - order.day > 1:
            raise ValueError("cancellation window has passed")
        for sku, qty in order.lines.items():
            p = self.catalog.get(sku)
            p.stock += qty
            p.sold -= qty
        order.history.append(order.status)
        order.status = "cancelled"
        return order.total

    def revenue(self):
        """Sum of totals of orders that are not cancelled."""
        return sum(o.total for o in self.orders.values() if o.status != "cancelled")
