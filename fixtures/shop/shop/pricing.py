"""Price helpers."""

DEFAULT_PROMO_PERCENT = 10


def discounted_price(price, percent=None):
    """Return `price` reduced by `percent` percent, rounded to cents.

    `percent=None` means "no explicit discount given": the store-wide promo applies.
    """
    percent = percent or DEFAULT_PROMO_PERCENT
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (100 - percent) / 100, 2)


def compute_tax(amount, rate):
    """Tax on `amount` at `rate` (e.g. 0.2 for 20%), rounded to cents."""
    return round(amount * rate, 2)
