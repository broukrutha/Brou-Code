import pytest

from marketlane.cart import Cart
from marketlane.catalog import Catalog


@pytest.fixture
def cat():
    c = Catalog()
    c.add("B1", "Wireless Mouse", 2499, "Electronics", stock=50, prime=True, weight_g=200)
    c.add("B2", "Mechanical Keyboard", 8999, "electronics", stock=5, prime=True, weight_g=1200)
    c.add("C1", "Coffee Grinder", 3999, "Kitchen", stock=3, weight_g=2000)
    c.add("C2", "Cast Iron Pan", 2999, "kitchen", stock=0, weight_g=3000)
    c.add("D1", "Desk Lamp", 1999, "Home", stock=20, prime=True, weight_g=900)
    return c


@pytest.fixture
def cart(cat):
    return Cart(cat)
