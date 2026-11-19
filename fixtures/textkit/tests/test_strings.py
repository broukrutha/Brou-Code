from textkit import slugify, title_case, word_count


def test_slugify_simple():
    assert slugify("Hello") == "hello"


def test_word_count():
    assert word_count("one two three") == 3


def test_title_case():
    assert title_case("hello world") == "Hello World"
