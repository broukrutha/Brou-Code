"""Shopping cart with save-for-later."""

MAX_PER_ITEM = 10


class Cart:
    def __init__(self, catalog):
        self.catalog = catalog
        self.items = {}         # sku -> qty
        self.saved = []         # skus saved for later, in order

    def add(self, sku, qty=1):
        """Add qty; the total for one item is capped by stock and by 10 per item. Returns the new quantity."""
        if qty < 1:
            raise ValueError("quantity must be at least 1")
        p = self.catalog.get(sku)
        new = self.items.get(sku, 0) + qty
        if new > p.stock:
            raise ValueError(f"only {p.stock} in stock")
        if new > MAX_PER_ITEM:
            raise ValueError(f"limit {MAX_PER_ITEM} per item")
        self.items[sku] = new
        return new

    def set_qty(self, sku, qty):
        """Set an exact quantity; 0 removes the item."""
        if qty < 0:
            raise ValueError("quantity cannot be negative")
        if qty == 0:
            self.items.pop(sku, None)
            return 0
        self.items.pop(sku, None)
        return self.add(sku, qty)

    def remove(self, sku):
        if sku not in self.items:
            raise KeyError(sku)
        del self.items[sku]

    def subtotal(self):
        return sum(self.catalog.get(s).price * q for s, q in self.items.items())

    def count(self):
        """Number of units in the cart."""
        return sum(self.items.values())

    def weight(self):
        return sum(self.catalog.get(s).weight_g * q for s, q in self.items.items())

    def save_for_later(self, sku):
        self.remove(sku)
        if sku not in self.saved:
            self.saved.append(sku)

    def move_to_cart(self, sku):
        if sku not in self.saved:
            raise KeyError(sku)
        self.add(sku, 1)
        self.saved.remove(sku)

    def all_prime(self):
        """True when every item in a non-empty cart is Prime-eligible."""
        return bool(self.items) and all(self.catalog.get(s).prime for s in self.items)
