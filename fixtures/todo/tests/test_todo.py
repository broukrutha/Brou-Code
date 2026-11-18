from datetime import date

from todo.models import Task, sort_by_priority
from todo.report import overdue, summary
from todo.storage import load_tasks, save_tasks


def test_roundtrip(tmp_path):
    p = tmp_path / "t.json"
    tasks = [Task("a", date(2024, 1, 2), "high"), Task("b")]
    save_tasks(p, tasks)
    assert load_tasks(p) == tasks


def test_overdue():
    t = Task("x", date(2024, 1, 1))
    assert overdue([t], date(2024, 2, 1)) == [t]


def test_summary():
    assert summary([Task("x", date(2024, 1, 1))], date(2024, 2, 1)) == "1 tasks, 1 overdue"


def test_sort_keeps_all():
    assert len(sort_by_priority([Task("a"), Task("b", priority="low")])) == 2
