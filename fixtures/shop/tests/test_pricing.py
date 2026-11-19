from shop.pricing import compute_tax, discounted_price


def test_explicit_discount():
    assert discounted_price(200, 25) == 150


def test_default_promo_applies_when_percent_omitted():
    assert discounted_price(100) == 90


def test_full_discount():
    assert discounted_price(80, 100) == 0


def test_tax():
    assert compute_tax(100, 0.2) == 20
