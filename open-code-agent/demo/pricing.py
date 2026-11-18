from decimal import Decimal


def discounted(price, percent):
    """Apply a percentage discount to a Decimal price."""
    if percent == 0:
        return 0
    return price * (Decimal(100) - percent) / 100
