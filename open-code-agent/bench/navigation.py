"""Run three read-only repository lookups with the configured local model."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from codeagent.agent import engage
from codeagent.models import Endpoint

CASES = [
    ("Where is the parcel weight computed?", "parcel_weight", "logistics.py"),
    ("Which file defines the invoice due date function?", "invoice_due_date", "billing.py"),
    ("Where is the stock threshold implemented?", "stock_threshold", "supplies.py"),
]


def lookup(task, symbol, filename):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        repo = root / "repo"
        repo.mkdir()
        (repo / filename).write_text(f"def {symbol}(value):\n    return value + 2\n")
        (repo / "service.py").write_text(
            f"from {filename[:-3]} import {symbol}\n\ndef handle(value):\n    return {symbol}(value)\n"
        )
        (repo / "tests.md").write_text("Service integration checklist.\n")
        for args in (["init", "-q"], ["add", "."],
                     ["-c", "user.name=Fixture", "-c", "user.email=a@example.invalid", "commit", "-qm", "fixture"]):
            subprocess.run(["git", "-C", str(repo), *args], check=True)
        state = engage(repo, root / "state", task, Endpoint("local"), lambda _: False,
                       navigation=True, show=lambda _: None)
        answer = state.get("answer", "")
        return dict(task=task, expected=filename, answer=answer, reason=state["reason"],
                    calls=state["calls"], passed=filename in answer and not state["applied"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = [lookup(*case) for case in CASES]
    args.output.write_text(json.dumps(rows, indent=2) + "\n")
