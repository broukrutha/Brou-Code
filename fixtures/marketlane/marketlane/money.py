"""Money in integer cents."""
import re


def format_price(cents):
    """1234 -> '$12.34'; 123456 -> '$1,234.56'; negative amounts get a leading minus."""
    sign = "-" if cents < 0 else ""
    dollars, rest = divmod(abs(cents), 100)
    return f"{sign}${dollars:,}.{rest:02d}"


def parse_price(text):
    """'$1,234.5' -> 123450. Accepts an optional $, thousands commas and up to two decimals."""
    t = text.strip().replace(",", "")
    m = re.fullmatch(r"\$?(\d+)(?:\.(\d{1,2}))?", t)
    if not m:
        raise ValueError(f"not a price: {text!r}")
    cents = (m.group(2) or "0").ljust(2, "0")
    return int(m.group(1)) * 100 + int(cents)


def percent_of(cents, percent):
    """percent% of an amount, rounded half up to the cent."""
    return (cents * percent * 2 + 100) // 200


def split_evenly(cents, n):
    """Split an amount into n parts that differ by at most one cent; earlier parts get the extra cents."""
    if n <= 0:
        raise ValueError("n must be positive")
    base, extra = divmod(cents, n)
    return [base + 1 if i < extra else base for i in range(n)]
