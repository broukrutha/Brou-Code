import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from todo.storage import load_tasks, save_tasks
from todo.models import Task

def test_missing(tmp_path):
    assert load_tasks(tmp_path / "nope.json") == []

def test_empty(tmp_path):
    p = tmp_path / "e.json"; p.write_text("")
    assert load_tasks(p) == []

def test_roundtrip_still_works(tmp_path):
    p = tmp_path / "t.json"; save_tasks(p, [Task("a")])
    assert load_tasks(p) == [Task("a")]
