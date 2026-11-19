from datetime import date

from todo.models import Task, sort_by_priority
from todo.report import overdue, summary
from todo.storage import load_tasks, save_tasks


def test_roundtrip(tmp_path):
    """Saving tasks and loading them back gives the same tasks."""
    p = tmp_path / "t.json"
    tasks = [Task("a", date(2024, 1, 2), "high"), Task("b")]
    save_tasks(p, tasks)
    assert load_tasks(p) == tasks


def test_overdue():
    """A task whose due date has passed is reported as overdue."""
    t = Task("x", date(2024, 1, 1))
    assert overdue([t], date(2024, 2, 1)) == [t]


def test_summary():
    """The summary counts all tasks and the overdue ones."""
    assert summary([Task("x", date(2024, 1, 1))], date(2024, 2, 1)) == "1 tasks, 1 overdue"


def test_sort_keeps_all():
    """Sorting by priority keeps every task."""
    assert len(sort_by_priority([Task("a"), Task("b", priority="low")])) == 2
