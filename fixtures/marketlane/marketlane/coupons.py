"""Coupons: percent off, fixed amount off, or free shipping."""
from dataclasses import dataclass

from .money import percent_of


@dataclass
class Coupon:
    code: str
    kind: str                  # percent | fixed | freeship
    value: int = 0             # percent (1-90) or cents
    min_subtotal: int = 0      # cents
    expires_day: int | None = None
    category: str | None = None
    single_use: bool = False
    used: bool = False


class CouponError(ValueError):
    pass


def validate(coupon, subtotal, today):
    if coupon.kind not in ("percent", "fixed", "freeship"):
        raise CouponError("unknown coupon kind")
    if coupon.single_use and coupon.used:
        raise CouponError("coupon already used")
    if coupon.expires_day is not None and today > coupon.expires_day:
        raise CouponError("coupon expired")
    if subtotal < coupon.min_subtotal:
        raise CouponError("order below the coupon minimum")
    if coupon.kind == "percent" and not 1 <= coupon.value <= 90:
        raise CouponError("bad percent")


def discount(cart, coupon, today):
    """Discount in cents for this cart. Category coupons only count matching items; never more than the base."""
    base = cart.subtotal()
    validate(coupon, base, today)
    if coupon.category is not None:
        base = sum(cart.catalog.get(s).price * q for s, q in cart.items.items()
                   if cart.catalog.get(s).category == coupon.category)
    if coupon.kind == "percent":
        return percent_of(base, coupon.value)
    if coupon.kind == "fixed":
        return min(coupon.value, base)
    return 0


def best(cart, coupons, today):
    """The valid coupon with the biggest discount (ties: alphabetical code); None if none apply."""
    scored = []
    for c in coupons:
        try:
            scored.append((-discount(cart, c, today), c.code, c))
        except CouponError:
            continue
    scored.sort(key=lambda s: (s[0], s[1]))
    return scored[0][2] if scored else None
