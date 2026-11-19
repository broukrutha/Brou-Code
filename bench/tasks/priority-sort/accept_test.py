import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from todo.models import Task, sort_by_priority

def test_order():
    ts = [Task("l", priority="low"), Task("h", priority="high"), Task("m", priority="medium")]
    assert [t.priority for t in sort_by_priority(ts)] == ["high", "medium", "low"]

def test_stable():
    ts = [Task("a", priority="high"), Task("b", priority="high")]
    assert [t.title for t in sort_by_priority(ts)] == ["a", "b"]
