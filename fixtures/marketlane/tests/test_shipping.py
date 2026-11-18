import pytest

from marketlane.shipping import cost, delivery_day


def test_standard_free_over_threshold_or_prime():
    """Standard shipping is free from $35.00 or with Prime, otherwise $5.99."""
    assert cost(3499, 500) == 599
    assert cost(3500, 500) == 0
    assert cost(100, 500, prime=True) == 0


def test_express_and_nextday():
    """Express is $12.99 (half with Prime); next-day is $19.99 and needs Prime."""
    assert cost(100, 500, "express") == 1299
    assert cost(100, 500, "express", prime=True) == 649
    assert cost(100, 500, "nextday", prime=True) == 1999
    with pytest.raises(ValueError):
        cost(100, 500, "nextday")
    with pytest.raises(ValueError):
        cost(100, 500, "teleport")


def test_heavy_surcharge():
    """Orders of 10 kg or more pay an $8.00 surcharge, even with free shipping."""
    assert cost(5000, 9999) == 0
    assert cost(5000, 10_000) == 800
    assert cost(100, 12_000, "express") == 1299 + 800


def test_delivery_skips_weekends():
    """Delivery counts business days only (days where day % 7 is 5 or 6 are the weekend)."""
    assert delivery_day(0, "nextday") == 1
    assert delivery_day(4, "nextday") == 7
    assert delivery_day(3, "express") == 7
    assert delivery_day(0, "standard") == 7
    with pytest.raises(ValueError):
        delivery_day(0, "drone")
