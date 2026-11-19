"""Stock keeping."""


class InsufficientStock(Exception):
    pass


class Inventory:
    def __init__(self):
        self._stock = {}

    def add_stock(self, sku, qty):
        if qty <= 0:
            raise ValueError("qty must be positive")
        self._stock[sku] = self._stock.get(sku, 0) + qty

    def remove_stock(self, sku, qty):
        self._stock[sku] = self._stock.get(sku, 0) - qty

    def available(self, sku):
        return self._stock.get(sku, 0)
