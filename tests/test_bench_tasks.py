"""The benchmark must be meaningful: hidden acceptance tests fail on the untouched fixture and
pass after the reference solution is applied through the real controller (oracle provider)."""
import pytest

from codeagent.bench import acceptance, load_tasks, prepare_repo, run_one

TASKS = load_tasks()


def test_task_set_shape():
    assert len(TASKS) >= 12
    assert sum(t["split"] == "heldout" for t in TASKS) >= 5
    assert all("/" not in t["prompt"] and ".py" not in t["prompt"] for t in TASKS)  # no filenames given


@pytest.mark.parametrize("task", TASKS, ids=[t["id"] for t in TASKS])
def test_acceptance_fails_before_and_passes_with_oracle(task, tmp_path):
    repo = prepare_repo(task, tmp_path)
    assert not acceptance(task, repo)["passed"], "acceptance passes on the unmodified fixture"
    row = run_one(task, "baseline", None, False, None, tmp_path / "out")
    assert row["status"] == "verified" and row["accepted"], row["accept_tail"]
