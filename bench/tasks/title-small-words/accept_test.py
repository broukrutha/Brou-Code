import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from textkit import title_case

def test_small_words():
    assert title_case("the lord of the rings") == "The Lord of the Rings"
    assert title_case("war and peace") == "War and Peace"
    assert title_case("a tale of two cities") == "A Tale of Two Cities"

def test_plain():
    assert title_case("hello world") == "Hello World"
