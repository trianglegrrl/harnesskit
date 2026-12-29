"""version_cmd comes from the checkout, so running it is running its code."""

import dataclasses
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

from harnesskit import cli, lock, pipeline, protocol
from harnesskit.declare_model import Artefact, Tool

TESTS = Path(__file__).parent
NAME = "speed-accuracy"


def use_version_cmd(repo):
    shutil.copytree(TESTS / "ok" / "version-cmd", repo.root, dirs_exist_ok=True)


@pytest.fixture
def versioned(repo):
    """A committed project whose subject version comes from a command."""
    use_version_cmd(repo)
    repo.commit("version command")
    return repo


@pytest.fixture
def locked(versioned):
    """Locked, with the marker of that run removed."""
    lock.add(versioned.root, NAME)
    versioned.commit("lock")
    versioned.push()
    ran(versioned).unlink()
    return versioned


def ran(repo):
    return repo.root / "marker"


def test_add_runs_it_and_records_the_argv(versioned):
    path = lock.add(versioned.root, NAME)
    subject = json.loads(path.read_text(encoding="utf-8"))["subject"]
    assert ran(versioned).exists()
    assert subject["version"] == "subject build one"
    assert subject["version_cmd"] == ["python3", "version.py", "{artefact}"]


def test_add_runs_nothing_from_an_uncommitted_bench(repo):
    use_version_cmd(repo)
    with pytest.raises(lock.LockError, match="uncommitted changes|not tracked"):
        lock.add(repo.root, NAME)
    assert not ran(repo).exists()


def test_add_runs_nothing_when_the_artefact_differs(versioned):
    versioned.overlay("lock-version-cmd-artefact-differs")
    with pytest.raises(lock.LockError, match="differs from the sha256"):
        lock.add(versioned.root, NAME)
    assert not ran(versioned).exists()


def test_verify_does_not_run_it_by_default(locked):
    result = lock.verify(locked.root, NAME)
    assert (result.summary, result.version) == ("ok", "not checked")
    assert not ran(locked).exists()


def test_verify_runs_it_on_request(locked):
    result = lock.verify(locked.root, NAME, run_version_cmd=True)
    assert (result.summary, result.version) == ("ok", "checked")
    assert ran(locked).exists()


def test_a_version_that_moved_is_named(locked, monkeypatch):
    monkeypatch.setenv("HK_TEST_VERSION_SUFFIX", " v2")
    result = lock.verify(locked.root, NAME, run_version_cmd=True)
    assert result.changes == ("subject: version",)


def test_a_changed_script_of_the_command_is_not_run(locked):
    path = locked.root / "version.py"
    path.write_text(path.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    with pytest.raises(lock.LockError, match="protocol differs from the lock.*version.py"):
        lock.verify(locked.root, NAME, run_version_cmd=True)
    assert not ran(locked).exists()
    assert lock.verify(locked.root, NAME).changes == ("protocol: version.py",)


@pytest.mark.parametrize(
    "broken, change, message",
    [
        (
            "lock-version-cmd-changed",
            ("subject: version_cmd",),
            "differs from the one in the lock",
        ),
        (
            "lock-version-cmd-artefact-differs",
            ("subject: artefact_sha256",),
            "artefact differs from the one in the lock",
        ),
    ],
)
def test_broken_fixture_is_refused_without_running(locked, broken, change, message):
    locked.overlay(broken)
    with pytest.raises(lock.LockError, match=message):
        lock.verify(locked.root, NAME, run_version_cmd=True)
    assert not ran(locked).exists()
    result = lock.verify(locked.root, NAME)
    assert result.changes == change
    assert not ran(locked).exists()


def test_an_edited_subject_record_does_not_verify(locked):
    path = locked.root / f"harness/locks/{NAME}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["subject"]["version"] = "forged"
    path.write_text(json.dumps(record), encoding="utf-8")
    result = lock.verify(locked.root, NAME)
    assert result.changes == (
        "subject: the lock's hash does not match its own contents",
    )


def test_the_command_has_a_time_limit(versioned, monkeypatch):
    path = versioned.root / "version.py"
    path.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    versioned.commit("slow version command")
    monkeypatch.setattr(protocol, "_VERSION_TIMEOUT_S", 0.2)
    with pytest.raises(lock.LockError, match="timed out"):
        lock.add(versioned.root, NAME)


def test_cli_says_whether_the_version_was_checked(locked, capsys):
    args = ["lock", "verify", NAME, "--root", str(locked.root)]
    assert cli.main(args) == 0
    assert "version: not checked" in capsys.readouterr().out
    assert not ran(locked).exists()
    assert cli.main([*args, "--run-version-cmd"]) == 0
    assert "version: checked\n" in capsys.readouterr().out
    assert ran(locked).exists()


def test_broken_bench_changed_after_the_lock_runs_nothing(locked):
    locked.overlay("lock-bench-changed")
    with pytest.raises(lock.LockError, match="protocol differs.*bench.toml"):
        lock.verify(locked.root, NAME, run_version_cmd=True)
    assert not ran(locked).exists()


def test_command_version_refuses_what_it_cannot_classify(tmp_path):
    touch = "open('marker', 'w').close()"
    tool = Tool(**dict.fromkeys(f.name for f in dataclasses.fields(Tool)))
    tool = dataclasses.replace(
        tool,
        artefact=Artefact("a", "0" * 64),
        resources=(),
        version_cmd=("python3", "-c", touch),
    )
    rules = pipeline.Rules({"python3": ()}, frozenset())
    with pytest.raises(protocol.ProtocolError, match="after launcher python3"):
        protocol.command_version(tmp_path, tool, rules, (), ())
    assert not (tmp_path / "marker").exists()


@pytest.mark.parametrize(
    "broken, why",
    [
        ("lock-version-cmd-unlocked-path", "version.py is not in the lock"),
        ("lock-version-cmd-with-problems", "declaration has problems"),
    ],
)
def test_broken_fixture_runs_no_version_cmd(locked, broken, why):
    folder = TESTS / "broken" / broken
    if (folder / "remove.txt").is_file():
        name = (folder / "remove.txt").read_text(encoding="utf-8").strip()
        path = locked.root / f"harness/locks/{NAME}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        del record["protocol"]["files"][name]  # the lock's hash still matches
        path.write_text(json.dumps(record), encoding="utf-8")
    else:
        locked.overlay(broken)
    with pytest.raises(lock.LockError, match=why):
        lock.verify(locked.root, NAME, run_version_cmd=True)
    assert not ran(locked).exists()


def test_version_cmd_is_given_nothing_on_stdin(tmp_path):
    """hk's own standard input is not the tool's to read."""
    script = "import sys; print(sys.stdin.read() or 'nothing')"
    reading, writing = os.pipe()
    os.write(writing, b"typed into hk\n")
    os.close(writing)
    saved = os.dup(0)
    os.dup2(reading, 0)
    try:
        found = protocol.run_version(tmp_path, [sys.executable, "-c", script], {})
    finally:
        os.dup2(saved, 0)
        os.close(saved)
        os.close(reading)
    assert found == "nothing"
