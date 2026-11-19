from shop.cart import Cart, Item


def test_cart_total_with_discount():
    cart = Cart()
    cart.add(Item("book", 20.0, qty=2, discount_percent=50))
    assert cart.total() == 20.0


def test_cart_default_promo():
    cart = Cart()
    cart.add(Item("pen", 10.0, qty=3))
    assert cart.total() == 27.0
