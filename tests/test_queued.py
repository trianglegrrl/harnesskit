"""A tool's working directory, pinned CPUs, and input a tool cannot read."""

import json
import shutil
from pathlib import Path

import pytest
from test_runner import edit, fake, go, plain, ran  # noqa: F401

from harnesskit import cli, declare, export, pinning, runner, score

TESTS = Path(__file__).parent


@pytest.mark.parametrize(
    "broken, why",
    [
        ("tool-cwd-elsewhere", "'cwd' must be '{work}' or '{artefact_dir}'"),
        ("tool-cannot-read-exit-zero", "'cannot_read_exit' must list exit codes"),
        ("config-cpus-zero", "'cpus' must be a whole number above 0"),
    ],
)
def test_broken_declarations(plain, tmp_path, broken, why):
    root = plain()
    shutil.copytree(TESTS / "broken" / broken, root, dirs_exist_ok=True)
    assert any(why in p for p in declare.check(root))
    with pytest.raises(runner.RunError, match="bench check"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_broken_subject_with_no_settings_source(tmp_path):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "score-project", root)
    shutil.copytree(TESTS / "broken/subject-no-settings-source", root, dirs_exist_ok=True)
    assert "tool subject: 'settings_source' is required" in declare.check(root)


def own_dir(plain):
    root = plain()
    fake(root, "from_own_dir")
    shutil.copy(root / "tools/model.txt", root / "tools/model.txt.bak")
    return root


def test_a_tool_may_start_from_its_artefacts_directory(plain, tmp_path):
    root = own_dir(plain)
    edit(root, "timeout_s = 30", 'timeout_s = 30\ncwd = "{artefact_dir}"')
    assert go(root, tmp_path).failed == 0
    assert not (root / "tools/dropped.txt").exists()  # nothing lands in the project


def test_by_default_a_tool_starts_in_its_work_directory(plain, tmp_path):
    assert go(own_dir(plain), tmp_path).failed == 2


def test_cpus_are_the_first_n_the_process_may_use():
    found = pinning.of(2, "linux", lambda name: "/bin/taskset", lambda pid: {7, 3, 5})
    assert found == (("/bin/taskset", "-c", "3,5"), "3,5")


@pytest.mark.parametrize(
    "cpus, platform, which",
    [
        (None, "linux", "/bin/taskset"),
        (2, "darwin", "/bin/taskset"),
        (2, "linux", None),
    ],
)
def test_where_nothing_can_pin(cpus, platform, which):
    found = pinning.of(cpus, platform, lambda name: which, lambda pid: {0, 1})
    assert found == ((), "not pinned")


def test_broken_more_cpus_than_the_machine_has():
    with pytest.raises(pinning.PinningError, match="asks for 4 cpus, 2 usable"):
        pinning.of(4, "linux", lambda name: "/bin/taskset", lambda pid: {0, 1})


def test_a_record_says_whether_it_was_pinned(plain, tmp_path, monkeypatch):
    root = plain()
    edit(root, "threads = 1", "threads = 1\ncpus = 1")
    monkeypatch.setattr(pinning, "of", lambda cpus: (("env",), "0") if cpus else ((), "not pinned"))
    record = go(root, tmp_path).records[0]
    assert (record["cpus"], record["pinned"]) == (1, "0")
    assert record["status"] == "ok"


def rejecting(root, tool="classifier.py", declared=True):
    shutil.copy(TESTS / "tools/rejects.py", root / "tools" / tool)
    if declared:
        edit(root, "timeout_s = 30", "timeout_s = 30\ncannot_read_exit = [65]")


def test_input_a_tool_cannot_read_is_not_a_failed_run(plain, tmp_path, capsys):
    root = plain()
    rejecting(root)
    args = ["bench", "run", "speed", "--root", str(root), "--pilot", "--results"]
    assert cli.main([*args, str(tmp_path / "results")]) == 0
    out = capsys.readouterr().out
    assert "main r1: cannot-read: the tool cannot read this input (exit status 65)" in out
    assert "2 run(s), 0 failed, 0 flagged, 2 could not read their input" in out


def test_the_same_exit_undeclared_is_a_failed_run(plain, tmp_path):
    root = plain()
    rejecting(root, declared=False)
    summary = go(root, tmp_path)
    assert (summary.failed, summary.unreadable) == (2, 0)


def other_rejects(root):
    path = root / "harness/bench.toml"
    text = path.read_text(encoding="utf-8")
    at = text.index('id = "other"')
    head, tail = text[:at], text[at:]
    tail = tail.replace('"tools/classifier.py"', '"tools/reject.py"')
    tail = tail.replace("timeout_s = 30", "timeout_s = 30\ncannot_read_exit = [65]", 1)
    path.write_text(head + tail, encoding="utf-8")
    shutil.copy(TESTS / "tools/rejects.py", root / "tools/reject.py")


def test_an_unreadable_input_is_exported_apart(benched):
    repo, results = benched(prepare=other_rejects)
    root = repo.root
    found = score.score(root, "accuracy", results)
    assert {cell.config for cell in found.cells} == {"subject", "subject-2threads"}
    document = export.export(root, "accuracy", results)
    assert document["cannot_read"] == [
        {
            "config": "other",
            "tool": "other",
            "input": "cohort-called",
            "reason": "the tool cannot read this input (exit status 65)",
        }
    ]
    assert [r["config"] for r in document["main"]["performance"]] == ["subject"]
    assert {c["verdict"] for c in document["criteria"]} == {"met", "cannot be evaluated"}


def test_wall_and_cpu_time_are_both_exported(benched):
    repo, results = benched()
    root = repo.root
    document = export.export(root, "accuracy", results)
    for row in document["main"]["performance"]:
        for kind in ("", "conversion_", "whole_route_", "prepare_"):
            assert f"{kind}wall_s" in row and f"{kind}cpu_s" in row
    converted = next(r for r in document["main"]["performance"] if r["config"] == "other")
    assert converted["whole_route_cpu_s"] > converted["cpu_s"] > 0
