"""Shipping prices and delivery dates."""

FREE_SHIPPING_MIN = 3500       # cents
STANDARD = 599
EXPRESS = 1299
NEXT_DAY = 1999
HEAVY_G = 10_000
HEAVY_SURCHARGE = 800


def cost(subtotal, weight_g, speed="standard", prime=False):
    """Standard is free for Prime or orders of $35+; express is half price for Prime; next-day is Prime only.

    Orders of 10 kg or more add a heavy surcharge, even when shipping is otherwise free.
    """
    if speed == "standard":
        price = 0 if prime or subtotal >= FREE_SHIPPING_MIN else STANDARD
    elif speed == "express":
        price = EXPRESS // 2 if prime else EXPRESS
    elif speed == "nextday":
        if not prime:
            raise ValueError("next-day delivery needs Prime")
        price = NEXT_DAY
    else:
        raise ValueError(f"unknown speed {speed!r}")
    if weight_g >= HEAVY_G:
        price += HEAVY_SURCHARGE
    return price


BUSINESS_DAYS = {"standard": 5, "express": 2, "nextday": 1}


def delivery_day(order_day, speed):
    """Business days only: day numbers where day % 7 in (5, 6) are weekend days and do not count."""
    if speed not in BUSINESS_DAYS:
        raise ValueError(f"unknown speed {speed!r}")
    day, left = order_day, BUSINESS_DAYS[speed]
    while left > 0:
        day += 1
        if day % 7 not in (5, 6):
            left -= 1
    return day
