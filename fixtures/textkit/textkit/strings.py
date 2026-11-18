"""String helpers."""
import re

SMALL_WORDS = {"a", "an", "the", "of", "and", "or", "in"}


def slugify(text):
    """URL slug: lowercase ASCII letters/digits separated by single dashes."""
    text = text.lower()
    return re.sub(r"[^a-z0-9]", "-", text)


def word_count(text):
    """Number of words in `text`."""
    return len(text.split())


def title_case(text):
    """Capitalise each word."""
    return " ".join(w.capitalize() for w in text.split())
