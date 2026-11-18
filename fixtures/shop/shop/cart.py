"""Shopping cart."""
from dataclasses import dataclass, field

from .pricing import discounted_price


@dataclass
class Item:
    name: str
    price: float
    qty: int = 1
    discount_percent: float | None = None


@dataclass
class Cart:
    items: list = field(default_factory=list)

    def add(self, item: Item) -> None:
        self.items.append(item)

    def line_total(self, item: Item) -> float:
        if item.discount_percent:
            unit = discounted_price(item.price, item.discount_percent)
        else:
            unit = discounted_price(item.price)
        return round(unit * item.qty, 2)

    def total(self) -> float:
        return round(sum(self.line_total(i) for i in self.items), 2)
