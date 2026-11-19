import os, sys
sys.path.insert(0, os.environ["BROUCODE_REPO"])
REPO = os.environ["BROUCODE_REPO"]

from textkit import slugify

def test_examples():
    assert slugify("Hello,  World!") == "hello-world"
    assert slugify("  --Already--Dashed--  ") == "already-dashed"
    assert slugify("Python 3.12 rocks") == "python-3-12-rocks"
    assert slugify("simple") == "simple"
