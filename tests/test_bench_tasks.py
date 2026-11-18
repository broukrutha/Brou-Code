"""The benchmark must be meaningful: hidden acceptance tests fail on the untouched fixture and
pass after the reference solution is applied through the real controller (oracle provider)."""
import pytest

from broucode.bench import acceptance, load_tasks, prepare_repo, run_one

TASKS = load_tasks()


def test_task_set_shape():
    assert len(TASKS) >= 12
    assert sum(t["split"] == "heldout" for t in TASKS) >= 5
    bugfix = [t for t in TASKS if t["split"] in ("tune", "heldout")]
    assert all("/" not in t["prompt"] and ".py" not in t["prompt"] for t in bugfix)  # bug reports name no files
    assert sum(t["split"] == "feature" for t in TASKS) >= 4                            # feature tasks on the big apps


@pytest.mark.parametrize("task", TASKS, ids=[t["id"] for t in TASKS])
def test_acceptance_fails_before_and_passes_with_oracle(task, tmp_path):
    repo = prepare_repo(task, tmp_path)
    assert not acceptance(task, repo)["passed"], "acceptance passes on the unmodified fixture"
    row = run_one(task, "baseline", None, False, None, tmp_path / "out")
    assert row["status"] == "verified" and row["accepted"], row["accept_tail"]


from broucode.bench import load_generated

GEN = load_generated()


def test_generated_suite_shape():
    """1000+ verified bug-fix tasks across the apps, with a hard two-bug tier, no file names in bug reports."""
    assert len(GEN) >= 1000
    tiers = {t["tier"] for t in GEN}
    assert tiers == {"small", "large", "hard"}
    assert sum(t["tier"] == "hard" for t in GEN) >= 300
    assert {t["repo"] for t in GEN} >= {"photogram", "tunebox", "marketlane"}
    assert all(".py" not in t["prompt"] for t in GEN)
    assert len({t["id"] for t in GEN}) == len(GEN)


import random as _random

SAMPLE = _random.Random(7).sample(GEN, 12) if GEN else []


@pytest.mark.parametrize("task", SAMPLE, ids=[t["id"] for t in SAMPLE])
def test_generated_task_fails_before_and_passes_with_oracle(task, tmp_path):
    repo = prepare_repo(task, tmp_path)
    assert not acceptance(task, repo)["passed"], "the injected bug must be caught by the hidden tests"
    row = run_one(task, "baseline", None, False, None, tmp_path / "out")
    assert row["status"] == "verified" and row["accepted"], row["accept_tail"]
