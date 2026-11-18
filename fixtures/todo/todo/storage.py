"""JSON persistence."""
import json
from datetime import date

from .models import Task


def save_tasks(path, tasks):
    data = [{"title": t.title, "due": t.due.isoformat() if t.due else None,
             "priority": t.priority, "done": t.done} for t in tasks]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def load_tasks(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    return [Task(d["title"], date.fromisoformat(d["due"]) if d.get("due") else None,
                 d.get("priority", "medium"), d.get("done", False)) for d in data]
