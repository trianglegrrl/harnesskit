"""A second scored run under the same lock is visible in the export of either."""

import json
import shutil

import pytest

from harnesskit import cli, export, runner
from harnesskit.measure import PortableMeasurer


@pytest.fixture
def twice(benched, tmp_path):
    repo, first = benched()
    second = tmp_path / "second"
    runner.run(repo.root, "accuracy", second, measurer=PortableMeasurer())
    return repo, first, second


def exported(repo, results):
    return export.export(repo.root, "accuracy", results)


def started(results):
    records = results.glob("runs/*/record.json")
    return min(json.loads(p.read_text("utf-8"))["started"] for p in records)


def test_one_run_has_no_others(benched, tmp_path, capsys):
    repo, results = benched()
    runner.run(
        repo.root, "accuracy", tmp_path / "pilot", pilot=True, measurer=PortableMeasurer()
    )
    document = exported(repo, results)
    assert document["results"] == "results"
    assert document["started"] == started(results)
    assert document["other_runs_under_this_lock"] == []


def test_broken_two_runs_name_each_other(twice):
    repo, first, second = twice
    for mine, other in ((first, second), (second, first)):
        document = exported(repo, mine)
        assert document["results"] == mine.name
        assert document["other_runs_under_this_lock"] == [
            {"results": other.name, "started": started(other)}
        ]


def test_broken_the_command_says_so(twice, tmp_path, capsys):
    repo, first, _ = twice
    argv = ["bench", "export", "accuracy", "--root", str(repo.root)]
    out = tmp_path / "out"
    assert cli.main([*argv, "--results", str(first), "--out", str(out)]) == 0
    assert "other scored runs under this lock: second (" in capsys.readouterr().out


def test_a_run_that_did_not_finish_is_listed(twice):
    repo, first, second = twice
    (second / "run.json").unlink()
    shutil.rmtree(second / "runs/006-other-r2")
    names = [r["results"] for r in exported(repo, first)["other_runs_under_this_lock"]]
    assert names == ["second"]


def test_a_run_under_another_subject_is_not_listed(twice):
    repo, first, second = twice
    for path in second.glob("runs/*/record.json"):
        record = json.loads(path.read_text("utf-8"))
        path.write_text(json.dumps(record | {"subject_hash": "0" * 64}), "utf-8")
    assert exported(repo, first)["other_runs_under_this_lock"] == []
