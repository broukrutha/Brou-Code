import pytest

from marketlane.coupons import Coupon, CouponError, best, discount


def test_percent_coupon(cart):
    """Percent coupons take that percentage of the subtotal, rounded half up."""
    cart.add("B1")
    assert discount(cart, Coupon("TEN", "percent", 10), 1) == 250


def test_fixed_coupon_capped(cart):
    """Fixed coupons never discount more than the order."""
    cart.add("D1")
    assert discount(cart, Coupon("BIG", "fixed", 5000), 1) == 1999
    assert discount(cart, Coupon("FIVE", "fixed", 500), 1) == 500


def test_coupon_rules(cart):
    """Coupons fail when expired, below the minimum, already used, or with a bad percent."""
    cart.add("D1")
    with pytest.raises(CouponError):
        discount(cart, Coupon("OLD", "percent", 10, expires_day=4), 5)
    assert discount(cart, Coupon("LAST", "percent", 10, expires_day=5), 5) == 200
    with pytest.raises(CouponError):
        discount(cart, Coupon("MIN", "fixed", 100, min_subtotal=2000), 1)
    assert discount(cart, Coupon("MINOK", "fixed", 100, min_subtotal=1999), 1) == 100
    with pytest.raises(CouponError):
        discount(cart, Coupon("ONCE", "fixed", 100, single_use=True, used=True), 1)
    with pytest.raises(CouponError):
        discount(cart, Coupon("BAD", "percent", 95), 1)
    with pytest.raises(CouponError):
        discount(cart, Coupon("??", "mystery", 1), 1)


def test_category_coupon(cart):
    """Category coupons only discount items in that category."""
    cart.add("B1")
    cart.add("D1")
    assert discount(cart, Coupon("HOME20", "percent", 20, category="home"), 1) == 400


def test_freeship_has_no_item_discount(cart):
    """Free-shipping coupons do not discount items."""
    cart.add("B1")
    assert discount(cart, Coupon("SHIP", "freeship"), 1) == 0


def test_best_coupon(cart):
    """The best coupon is the valid one with the biggest discount; ties go to the alphabetically first code."""
    cart.add("B2")
    coupons = [Coupon("A10", "percent", 10), Coupon("FIX", "fixed", 1000), Coupon("EXP", "percent", 50, expires_day=0),
               Coupon("B10", "percent", 10)]
    assert best(cart, coupons, 1).code == "FIX"
    assert best(cart, coupons[:1] + coupons[3:], 1).code == "A10"
    assert best(cart, [Coupon("EXP", "percent", 50, expires_day=0)], 1) is None
