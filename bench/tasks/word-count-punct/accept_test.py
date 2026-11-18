import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from textkit import word_count

def test_punctuation_tokens_ignored():
    assert word_count("wait ... what - really") == 3
    assert word_count("- -- ...") == 0

def test_normal():
    assert word_count("one two three") == 3
    assert word_count("it's 2 o'clock") == 3
