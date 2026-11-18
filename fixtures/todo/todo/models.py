"""Domain model."""
from dataclasses import dataclass
from datetime import date

PRIORITIES = ("high", "medium", "low")


def parse_priority(value):
    """Normalise a user-supplied priority string; raise ValueError if unknown."""
    v = str(value).strip().lower()
    if v not in PRIORITIES:
        raise ValueError(f"unknown priority: {value!r}")
    return v


@dataclass
class Task:
    title: str
    due: date | None = None
    priority: str = "medium"
    done: bool = False


def sort_by_priority(tasks):
    """Most urgent first."""
    return sorted(tasks, key=lambda t: t.priority)
