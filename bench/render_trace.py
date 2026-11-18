"""Render a session (state.json + trace.jsonl) plus the captured terminal log as markdown.

    python bench/render_trace.py SESSION_DIR TERMINAL_LOG > docs/demo-trace.md
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path


def main(session_dir: str, terminal_log: str) -> None:
    d = Path(session_dir)
    state = json.loads((d / "state.json").read_text(encoding="utf-8"))
    events = [json.loads(l) for l in (d / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    term = Path(terminal_log).read_text(encoding="utf-8", errors="replace")
    term = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", term).replace("\r", "")
    c = state["counters"]
    print("# End-to-end trace (real model)\n")
    print(f"* Task: `{state['task']}`")
    print(f"* Result: **{state['status']}** - {state['stop_reason']}")
    print(f"* Usage: {c['model_calls']} model calls, {c['prompt_tokens']:,} input + {c['completion_tokens']:,} output tokens, "
          f"model {c['model_time_s']:.0f}s, tests {c['test_time_s']:.1f}s, wall {c['wall_s']:.0f}s\n")
    print("## Terminal session (approval typed by the user)\n\n```text\n" + term.strip() + "\n```\n")
    print("## Structured trace (`trace.jsonl`)\n")
    print("| # | event | state | tool / detail | latency s | input tok | output tok |")
    print("|---|---|---|---|---|---|---|")
    for i, e in enumerate(events, 1):
        detail = e.get("tool") or ""
        if e["event"] == "tool":
            detail = f"{e.get('tool')} {e.get('args', '')}"[:90]
        elif e["event"] == "test":
            detail = f"{' '.join(e['command'][-3:])} -> exit {e['exit_code']} ({e['by']})"
        elif e["event"] == "approval":
            detail = f"{e['path']}: {e['decision']}"
        elif e["event"] == "finish":
            detail = f"{e['status']}: {e['reason']}"
        elif e["event"] == "inspect":
            detail = f"{e['files']} files, git status: {e['git_status'] or 'clean'}"
        detail = detail.replace("|", "\\|")
        print(f"| {i} | {e['event']} | {e.get('state', '')} | {detail} | {e.get('latency_s', '')} | "
              f"{e.get('prompt_tokens', '')} | {e.get('completion_tokens', '')} |")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
