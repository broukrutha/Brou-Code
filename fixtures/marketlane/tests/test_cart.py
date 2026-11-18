import pytest


def test_add_and_totals(cart):
    """Adding items updates the quantity, unit count, subtotal and weight."""
    assert cart.add("B1", 2) == 2
    assert cart.add("D1") == 1
    assert cart.count() == 3
    assert cart.subtotal() == 2 * 2499 + 1999
    assert cart.weight() == 2 * 200 + 900


def test_stock_and_per_item_limits(cart):
    """You cannot add more than the stock or more than 10 of one item; exactly the limit is fine."""
    cart.add("B2", 5)
    with pytest.raises(ValueError):
        cart.add("B2", 1)
    cart.add("B1", 10)
    with pytest.raises(ValueError):
        cart.add("B1", 1)
    with pytest.raises(ValueError):
        cart.add("C2", 1)


def test_add_rejects_zero(cart):
    """Quantities below 1 are rejected when adding."""
    with pytest.raises(ValueError):
        cart.add("B1", 0)


def test_set_qty(cart):
    """Setting a quantity replaces it; 0 removes the item; negatives are rejected."""
    cart.add("B1", 3)
    assert cart.set_qty("B1", 1) == 1 and cart.items["B1"] == 1
    assert cart.set_qty("B1", 0) == 0 and "B1" not in cart.items
    with pytest.raises(ValueError):
        cart.set_qty("B1", -1)


def test_remove_missing(cart):
    """Removing an item that is not in the cart raises KeyError."""
    with pytest.raises(KeyError):
        cart.remove("B1")


def test_save_for_later_and_back(cart):
    """Saving for later moves an item out of the cart once; moving it back adds one unit."""
    cart.add("B1", 2)
    cart.save_for_later("B1")
    assert "B1" not in cart.items and cart.saved == ["B1"]
    cart.move_to_cart("B1")
    assert cart.items["B1"] == 1 and cart.saved == []
    with pytest.raises(KeyError):
        cart.move_to_cart("B1")


def test_all_prime(cart):
    """A cart is all-Prime only when it is non-empty and every item is Prime-eligible."""
    assert cart.all_prime() is False
    cart.add("B1")
    assert cart.all_prime() is True
    cart.add("C1")
    assert cart.all_prime() is False
