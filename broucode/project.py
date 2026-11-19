"""Project mode: build something big in verified steps.

    plan (read-only)  ->  milestone 1  ->  verify  ->  milestone 2  ->  verify  ->  ...

Each milestone is a normal follow-up turn in the same session, so the model keeps its context, every edit
still goes through approval (or auto-accept), and the controller's full-suite check gates each step.
The run stops at the first milestone that is not verified, so problems never pile up.
"""
from __future__ import annotations

import re
from typing import Callable

ITEM = re.compile(r"^\s*(?:\d+[.):]|[-*•])\s+(.+?)\s*$", re.M)
OK = ("verified", "no_change")


def parse_milestones(plan: str, limit: int = 12) -> list[str]:
    """Numbered or bulleted lines of a plan; falls back to non-empty lines."""
    items = [m.strip() for m in ITEM.findall(plan or "") if len(m.strip()) > 3]
    if not items:
        items = [l.strip() for l in (plan or "").splitlines() if len(l.strip()) > 3]
    return items[:limit]


def write_progress(agent, spec: str, milestones: list[str], results: list[tuple[str, str]]) -> None:
    lines = [f"# Build plan\n\n{spec}\n"]
    for i, m in enumerate(milestones):
        status = results[i][1] if i < len(results) else None
        box = "x" if status in OK else (" " if status is None else "!")
        lines.append(f"- [{box}] {i + 1}. {m}" + (f"  ({status})" if status and status not in OK else ""))
    try:
        (agent.session.dir / "PLAN.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def execute_milestones(agent, milestones: list[str], spec: str = "", emit: Callable[[str], None] = print,
                       on_outcome: Callable | None = None) -> list[tuple[str, str]]:
    results: list[tuple[str, str]] = []
    n = len(milestones)
    for i, m in enumerate(milestones, 1):
        emit(f"[milestone] {i}/{n}: {m}")
        out = agent.follow_up(f"Milestone {i} of {n}: {m}\nImplement ONLY this milestone. Add or update tests for it, "
                              f"run them, then finish with what now works.")
        results.append((m, out.status))
        write_progress(agent, spec, milestones, results)
        if on_outcome:
            on_outcome(out)
        if out.status not in OK:
            emit(f"[milestone] stopped at {i}/{n}: {out.status} - {out.stop_reason}")
            break
    return results


def run_project(agent, spec: str, emit: Callable[[str], None] = print, limit: int = 12) -> dict:
    """Plan with the build-app skill (when available), then execute the milestones one by one."""
    request = f"/build-app {spec}" if "build-app" in agent.skills else spec
    plan = agent.run(request + "\n\nReply with a numbered list of milestones (at most "
                     f"{limit}), each small enough to build and test in one step.", plan=True)
    if plan.status != "planned":
        return {"status": plan.status, "reason": plan.stop_reason, "milestones": [], "results": []}
    milestones = parse_milestones(plan.summary, limit) or [spec]
    emit("[plan] " + " | ".join(f"{i + 1}. {m}" for i, m in enumerate(milestones)))
    write_progress(agent, spec, milestones, [])
    results = execute_milestones(agent, milestones, spec, emit)
    done = sum(1 for _, s in results if s in OK)
    return {"status": "verified" if done == len(milestones) else "partial", "milestones": milestones,
            "results": results, "completed": done}
