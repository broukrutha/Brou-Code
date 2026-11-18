import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from textkit import truncate

def test_cut():
    out = truncate("hello world", 8)
    assert out == "hello..."
    assert len(out) <= 8

def test_no_cut():
    assert truncate("short", 10) == "short"
    assert truncate("exactly10!", 10) == "exactly10!"
