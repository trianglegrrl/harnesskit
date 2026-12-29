"""Launchers, re-checks during a run, and what a pilot keeps."""

import json
import shutil
from pathlib import Path

import pytest
from test_runner import commit_lock_push, edit, fake, fresh, go, plain, ran, use  # noqa: F401

from harnesskit import cli, declare, hashing, runner

TESTS = Path(__file__).parent


@pytest.mark.parametrize(
    "broken",
    [
        "run-sh-clustered",
        "run-perl-clustered",
        "run-node-eval",
        "run-php-r",
        "run-undeclared-launcher",
        "run-unlisted-option",
    ],
)
def test_broken_launcher_use_runs_nothing(tmp_path, monkeypatch, broken):
    monkeypatch.setenv("HK_MARKER", str(tmp_path / "marker"))
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    use(root, broken)
    assert any("launcher" in p for p in declare.check(root))
    with pytest.raises(runner.RunError, match="bench check"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_the_launchers_used_are_recorded(plain, tmp_path):
    summary = go(plain(), tmp_path)
    stored = json.loads((summary.results / "run.json").read_text("utf-8"))
    used = stored["launchers"]["python3"]
    assert Path(used["path"]).is_absolute()
    assert used["sha256"] == hashing.sha256_file(Path(used["path"]))
    assert summary.records[0]["command"][0] == used["path"]


def test_broken_tool_that_rewrites_its_wrapper_fails_the_run(plain, tmp_path):
    root = plain("run-rewrites-wrapper")
    with pytest.raises(runner.RunError, match="tools/classifier.py changed"):
        go(root, tmp_path)
    assert not (tmp_path / "results/run.json").exists()
    assert not list((tmp_path / "results").rglob("calls.tsv"))


def test_a_parser_rewritten_by_the_tool_is_never_run(fresh, tmp_path, monkeypatch):
    fake(fresh.root, "rewrites_parser")
    commit_lock_push(fresh)
    monkeypatch.setenv("HK_EDIT", str(fresh.root / "project_bench.py"))
    with pytest.raises(runner.RunError, match="project_bench.py changed"):
        go(fresh.root, tmp_path, pilot=False)


def test_broken_pilot_of_a_tool_that_calls_nothing_is_flagged(plain, tmp_path, capsys):
    root = plain("run-pilot-all-no-calls")
    args = ["bench", "run", "speed", "--root", str(root), "--pilot", "--results"]
    assert cli.main([*args, str(tmp_path / "results")]) == 0
    out = capsys.readouterr().out
    assert "flagged: no-call share 1.00 is over max_no_call 0.2" in out
    assert out.count("no-call share 1.00, wall ") == 2
    record = json.loads(next((tmp_path / "results").rglob("record.json")).read_text("utf-8"))
    assert (record["calls"], record["no_calls"], record["failed_samples"]) == (0, 3, 0)
    assert record["flags"]
    assert not list((tmp_path / "results").rglob("calls.tsv"))
    assert not list((tmp_path / "results").rglob("output"))


def test_a_pilot_keeps_counts_and_no_call_values(plain, tmp_path):
    root = plain()
    old = hashing.sha256_file(root / "tools/model.txt")
    edit(root, "S1\tCALL-A", "S1\tQQQ", "tools/model.txt")
    edit(root, old, hashing.sha256_file(root / "tools/model.txt"))
    summary = go(root, tmp_path)
    assert summary.records[0]["calls"] == 3
    everything = "".join(
        p.read_bytes().decode("utf-8", "replace")
        for p in summary.results.rglob("*")
        if p.is_file()
    )
    assert "QQQ" not in everything
