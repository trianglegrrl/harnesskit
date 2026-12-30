"""A criterion that could never get a verdict is named before the run
(issue 8): a warning from `bench check`, a refusal from `lock add`."""

import os
import shutil

import pytest
from conftest import TESTS, Repo

from harnesskit import cli, declare, lock, pairing

PAIRS = "criterion {} (pair-conflicts): no truth {}yields this for both subject and other"
SECOND_DATASET = """
[[dataset]]
id = "cohort-2"
public = true
manifest = "data/cohort.sha256"
samples = "data/cohort.samples"

[[input]]
id = "cohort-2-raw"
dataset = "cohort-2"
tools = ["other"]
format = "txt"
made_by = "as published"
manifest = "data/cohort.sha256"

[[config]]
id = "other-2"
analysis = ["accuracy"]
tool = "other"
input = "cohort-2-raw"
tree = "pt"
threads = 1
repetitions = 1
primary = true
"""


def scoring_project(tmp_path, *broken, base="score-project"):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / base, root)
    for name in broken:
        assert (TESTS / "broken" / name).is_dir()
        shutil.copytree(TESTS / "broken" / name, root, dirs_exist_ok=True)
    return root


def check(root, capsys):
    code = cli.main(["bench", "check", "--root", str(root)])
    return code, capsys.readouterr().out.splitlines()


@pytest.fixture
def committed(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def make(root):
        repo = Repo(root, tmp_path / "remote.git")
        repo.commit("project")
        return repo

    return make


def test_broken_bench_check_warns_of_a_measure_no_declared_truth_yields(
    tmp_path, capsys
):
    root = scoring_project(tmp_path, "criterion-no-declared-truth")
    code, lines = check(root, capsys)
    assert [n for n in lines if "criterion" in n] == [
        f"warning: analysis accuracy: {PAIRS.format(n, 'declared ')}" for n in (3, 4)
    ]
    assert code == 0 and lines[-1] == "bench check: ok"


def test_broken_lock_add_refuses_a_measure_no_declared_truth_yields(
    tmp_path, committed
):
    repo = committed(scoring_project(tmp_path, "criterion-no-declared-truth"))
    with pytest.raises(lock.LockError, match="criterion 3 .pair-conflicts.: no truth"):
        lock.add(repo.root, "accuracy")


def test_broken_lock_add_refuses_a_truth_the_log_does_not_name(
    tmp_path, committed, capsys
):
    """The truth is declared, so `bench check` cannot see it: the log decides."""
    root = scoring_project(tmp_path, "criterion-truth-not-in-log")
    code, lines = check(root, capsys)
    assert code == 0 and not [n for n in lines if "criterion" in n]
    repo = committed(root)
    said = PAIRS.format(3, "named in the method log ")
    with pytest.raises(lock.LockError) as refused:
        lock.add(repo.root, "accuracy")
    assert said in str(refused.value)


def test_a_subject_relock_is_not_refused_for_it(tmp_path, committed, monkeypatch):
    """A project locked before this check can still follow a subject change."""
    repo = committed(scoring_project(tmp_path, "criterion-truth-not-in-log"))
    with monkeypatch.context() as patch:
        patch.setattr(pairing, "unevaluable", lambda *args: [])
        lock.add(repo.root, "accuracy")
    repo.commit("lock")
    assert lock.add(repo.root, "accuracy", subject_only=True).name == "accuracy.2.json"
    log = repo.root / "METHOD_LOG.md"
    entry = log.read_text("utf-8").split("## 1. Compare accuracy (2026-12-20)")[1]
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(f"\n## 2. Again (2026-12-21){entry}")
    repo.commit("a second entry")
    with pytest.raises(lock.LockError, match="criterion 3"):
        lock.add(repo.root, "accuracy.3")  # a new protocol lock is checked


def test_broken_no_single_primary_of_the_subject_is_seen_for_time_and_memory_too(
    tmp_path, capsys
):
    root = scoring_project(tmp_path)
    bench = root / "harness/bench.toml"
    bench.write_text(bench.read_text("utf-8") + SECOND_DATASET, encoding="utf-8")
    assert declare.load(root).problems == ()
    code, lines = check(root, capsys)
    said = "no single primary of the subject to compare with other-2"
    assert [n for n in lines if "criterion" in n] == [
        f"warning: analysis accuracy: criterion {n} ({measure}): {said}"
        for n, measure in (
            (1, "conflicts"),
            (2, "exact"),
            (3, "pair-conflicts"),
            (4, "pair-conflicts"),
            (6, "peak_mb"),
        )
    ]


@pytest.mark.parametrize(
    "base", ["project", "schema32", "score-project", "score-self", "score-thinned"]
)
def test_the_passing_projects_have_no_such_criterion(tmp_path, capsys, base):
    """score-self and score-thinned reach their truth through config_pairs, not
    through a dataset."""
    _, lines = check(scoring_project(tmp_path, base=base), capsys)
    assert not [n for n in lines if "criterion" in n]


def test_the_check_and_the_verdict_pair_configs_with_one_function():
    from harnesskit import criteria

    assert criteria.pairing.sides is pairing.sides
