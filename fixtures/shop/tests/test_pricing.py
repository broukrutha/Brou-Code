from shop.pricing import compute_tax, discounted_price


def test_explicit_discount():
    """An explicit percentage discount reduces the price by that percentage."""
    assert discounted_price(200, 25) == 150


def test_default_promo_applies_when_percent_omitted():
    """When no discount is given, the store-wide 10% promo applies."""
    assert discounted_price(100) == 90


def test_full_discount():
    """A 100% discount makes the item free."""
    assert discounted_price(80, 100) == 0


def test_tax():
    """Tax is the amount times the rate, rounded to cents."""
    assert compute_tax(100, 0.2) == 20
