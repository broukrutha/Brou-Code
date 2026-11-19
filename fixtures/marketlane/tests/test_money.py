import pytest

from marketlane.money import format_price, parse_price, percent_of, split_evenly


@pytest.mark.parametrize("cents,text", [(0, "$0.00"), (5, "$0.05"), (1234, "$12.34"), (123456, "$1,234.56"), (-250, "-$2.50")])
def test_format_price(cents, text):
    """Prices show as $1,234.56 with two decimals; negatives get a leading minus."""
    assert format_price(cents) == text


@pytest.mark.parametrize("text,cents", [("$12.34", 1234), ("12", 1200), ("$1,234.5", 123450), (" 0.07 ", 7)])
def test_parse_price(text, cents):
    """Prices parse with an optional $, commas, and up to two decimals."""
    assert parse_price(text) == cents


@pytest.mark.parametrize("bad", ["", "abc", "$1.234", "1.2.3", "-5"])
def test_parse_price_rejects(bad):
    """Malformed prices are rejected."""
    with pytest.raises(ValueError):
        parse_price(bad)


@pytest.mark.parametrize("cents,pct,out", [(1000, 10, 100), (1005, 10, 101), (1004, 10, 100), (999, 50, 500), (0, 25, 0)])
def test_percent_of_rounds_half_up(cents, pct, out):
    """Percentages round half up to the cent."""
    assert percent_of(cents, pct) == out


def test_split_evenly():
    """Splitting gives parts within one cent of each other, extra cents first, summing to the total."""
    assert split_evenly(100, 3) == [34, 33, 33]
    assert split_evenly(5, 5) == [1, 1, 1, 1, 1]
    assert sum(split_evenly(1001, 7)) == 1001
    with pytest.raises(ValueError):
        split_evenly(100, 0)
