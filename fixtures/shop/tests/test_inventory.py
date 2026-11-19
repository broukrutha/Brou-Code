from shop.inventory import Inventory


def test_add_and_remove():
    inv = Inventory()
    inv.add_stock("A", 5)
    inv.remove_stock("A", 2)
    assert inv.available("A") == 3
