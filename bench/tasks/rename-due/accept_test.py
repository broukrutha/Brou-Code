import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

import json
from datetime import date
from todo.models import Task
from todo.storage import load_tasks, save_tasks
from todo.report import overdue

def test_field_renamed():
    t = Task("a", due_date=date(2024, 1, 1))
    assert t.due_date == date(2024, 1, 1)
    assert not hasattr(t, "due")

def test_old_files_load(tmp_path):
    p = tmp_path / "old.json"
    p.write_text(json.dumps([{"title": "a", "due": "2024-01-02", "priority": "high", "done": False}]))
    assert load_tasks(p)[0].due_date == date(2024, 1, 2)

def test_new_format(tmp_path):
    p = tmp_path / "n.json"; save_tasks(p, [Task("a", due_date=date(2024, 1, 3))])
    data = json.loads(p.read_text())
    assert data[0]["due_date"] == "2024-01-03"
    assert load_tasks(p)[0].due_date == date(2024, 1, 3)

def test_report_uses_new_field():
    t = Task("x", due_date=date(2024, 1, 1))
    assert overdue([t], date(2024, 2, 1)) == [t]
