"""Reports over task lists."""


def overdue(tasks, today):
    """Tasks whose due date has passed."""
    return [t for t in tasks if t.due and t.due < today]


def summary(tasks, today):
    late = overdue(tasks, today)
    return f"{len(tasks)} tasks, {len(late)} overdue"
