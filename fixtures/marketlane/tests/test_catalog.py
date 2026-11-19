import pytest


def test_add_validation(cat):
    """Duplicate SKUs, non-positive prices and negative stock are rejected; categories are lowercased."""
    with pytest.raises(ValueError):
        cat.add("B1", "x", 100, "a")
    with pytest.raises(ValueError):
        cat.add("Z1", "x", 0, "a")
    with pytest.raises(ValueError):
        cat.add("Z2", "x", 100, "a", stock=-1)
    assert cat.add("Z3", "x", 1, "Toys").category == "toys"


def test_get_unknown(cat):
    """Unknown SKUs raise KeyError."""
    with pytest.raises(KeyError):
        cat.get("nope")


def test_rating_average(cat):
    """Ratings average to one decimal, are 0.0 when unrated, and must be 1-5 stars."""
    assert cat.get("B1").rating == 0.0
    for s in (5, 4, 4):
        cat.rate("B1", s)
    assert cat.get("B1").rating == 4.3
    with pytest.raises(ValueError):
        cat.rate("B1", 0)
    with pytest.raises(ValueError):
        cat.rate("B1", 6)


def test_search_words_all_must_match(cat):
    """Search needs every query word in the title, case-insensitively."""
    assert [p.sku for p in cat.search("wireless MOUSE")] == ["B1"]
    assert cat.search("wireless keyboard") == []


def test_search_filters(cat):
    """Category, inclusive price bounds, Prime-only and in-stock filters all apply."""
    assert {p.sku for p in cat.search(category="KITCHEN")} == {"C1", "C2"}
    assert {p.sku for p in cat.search(min_price=2499, max_price=3999)} == {"B1", "C1", "C2"}
    assert {p.sku for p in cat.search(prime_only=True)} == {"B1", "B2", "D1"}
    assert {p.sku for p in cat.search(in_stock=True)} == {"B1", "B2", "C1", "D1"}


def test_search_sorting(cat):
    """Price sorts go both ways; rating sorts highest first with more ratings breaking ties."""
    assert [p.sku for p in cat.search(sort="price_asc")][:2] == ["D1", "B1"]
    assert [p.sku for p in cat.search(sort="price_desc")][:2] == ["B2", "C1"]
    cat.rate("D1", 5)
    cat.rate("B1", 5)
    cat.rate("B1", 5)
    assert [p.sku for p in cat.search(sort="rating")][:2] == ["B1", "D1"]
    with pytest.raises(ValueError):
        cat.search(sort="random")


def test_search_relevance(cat):
    """Relevance puts titles starting with the query first, then best sellers, then SKU."""
    cat.add("E1", "Lamp Shade", 999, "home")
    cat.get("D1").sold = 9
    assert [p.sku for p in cat.search("lamp")] == ["E1", "D1"]
    assert [p.sku for p in cat.search(category="home")] == ["D1", "E1"]


def test_categories(cat):
    """Categories list product counts alphabetically."""
    assert cat.categories() == {"electronics": 2, "home": 1, "kitchen": 2}


def test_bestsellers(cat):
    """Best sellers are the most sold products (ties by SKU), excluding unsold ones, optionally per category."""
    cat.get("B1").sold = 5
    cat.get("D1").sold = 5
    cat.get("C1").sold = 7
    assert [p.sku for p in cat.bestsellers()] == ["C1", "B1", "D1"]
    assert [p.sku for p in cat.bestsellers(category="electronics")] == ["B1"]
    assert [p.sku for p in cat.bestsellers(n=1)] == ["C1"]
