from textkit import slugify, title_case, word_count


def test_slugify_simple():
    """Slugify lowercases a single word."""
    assert slugify("Hello") == "hello"


def test_word_count():
    """Words separated by spaces are counted."""
    assert word_count("one two three") == 3


def test_title_case():
    """Title case capitalises every word."""
    assert title_case("hello world") == "Hello World"
