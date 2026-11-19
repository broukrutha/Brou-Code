"""Products, search and ratings."""
from dataclasses import dataclass


@dataclass
class Product:
    sku: str
    title: str
    price: int            # cents
    category: str
    stock: int = 0
    prime: bool = False
    weight_g: int = 500
    rating_sum: int = 0
    rating_count: int = 0
    sold: int = 0

    @property
    def rating(self):
        """Average stars rounded to one decimal; 0.0 when unrated."""
        if self.rating_count == 0:
            return 0.0
        return round(self.rating_sum / self.rating_count + 1e-9, 1)


class Catalog:
    def __init__(self):
        self.products = {}

    def add(self, sku, title, price, category, stock=0, prime=False, weight_g=500):
        if sku in self.products:
            raise ValueError(f"duplicate sku {sku}")
        if price <= 0:
            raise ValueError("price must be positive")
        if stock < 0:
            raise ValueError("stock cannot be negative")
        p = Product(sku, title, price, category.lower(), stock, prime, weight_g)
        self.products[sku] = p
        return p

    def get(self, sku):
        if sku not in self.products:
            raise KeyError(f"unknown sku {sku}")
        return self.products[sku]

    def rate(self, sku, stars):
        if not 1 <= stars <= 5:
            raise ValueError("stars must be 1-5")
        p = self.get(sku)
        p.rating_sum += stars
        p.rating_count += 1

    def search(self, query="", category=None, min_price=None, max_price=None, prime_only=False, in_stock=False,
               sort="relevance"):
        """Filter and sort products.

        query matches every word in the title (case-insensitive). Prices are inclusive bounds in cents.
        sort: relevance (title starts with the query first, then best sellers), price_asc, price_desc, rating
        (highest first, more ratings breaking ties). Ties always fall back to sku.
        """
        words = query.lower().split()
        hits = []
        for p in self.products.values():
            title = p.title.lower()
            if any(w not in title for w in words):
                continue
            if category is not None and p.category != category.lower():
                continue
            if min_price is not None and p.price < min_price:
                continue
            if max_price is not None and p.price > max_price:
                continue
            if prime_only and not p.prime:
                continue
            if in_stock and p.stock <= 0:
                continue
            hits.append(p)
        q = query.lower().strip()
        keys = {
            "relevance": lambda p: (not (q and p.title.lower().startswith(q)), -p.sold, p.sku),
            "price_asc": lambda p: (p.price, p.sku),
            "price_desc": lambda p: (-p.price, p.sku),
            "rating": lambda p: (-p.rating, -p.rating_count, p.sku),
        }
        if sort not in keys:
            raise ValueError(f"unknown sort {sort!r}")
        return sorted(hits, key=keys[sort])

    def categories(self):
        """Category -> number of products, alphabetical."""
        counts = {}
        for p in self.products.values():
            counts[p.category] = counts.get(p.category, 0) + 1
        return dict(sorted(counts.items()))

    def bestsellers(self, n=3, category=None):
        items = [p for p in self.products.values() if p.sold > 0 and (category is None or p.category == category)]
        return sorted(items, key=lambda p: (-p.sold, p.sku))[:n]
