import os, sys
sys.path.insert(0, os.environ["CODEAGENT_REPO"])
REPO = os.environ["CODEAGENT_REPO"]

from datetime import date
from todo.models import Task
from todo.report import overdue, summary

def test_done_excluded():
    a = Task("a", date(2024, 1, 1), done=True); b = Task("b", date(2024, 1, 1))
    assert overdue([a, b], date(2024, 2, 1)) == [b]
    assert summary([a, b], date(2024, 2, 1)) == "2 tasks, 1 overdue"
