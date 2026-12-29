"""One probe of network isolation, and its prefix on every command a project
declares."""

import json

import pytest
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fresh,
    go,
    plain,
    ran,
)

from harnesskit import cli, lock, measure, runner

CONVERTER = 'run = ["python3", "{artefact}", "{input}", "{output}"]\n'
LISTED = 'protocol_files = ["tools/names.py"]'


def names(root, seen):
    """A version_cmd that says it ran."""
    text = (
        "import sys\n"
        f"with open({str(seen)!r}, 'a') as handle:\n"
        "    handle.write(sys.argv[1] + '\\n')\n"
        "print('1.0')\n"
    )
    (root / "tools/names.py").write_text(text, encoding="utf-8")


def version_cmd(who):
    return f'version_cmd = ["python3", "tools/names.py", "{who}"]'


def fake_isolation(tmp_path, monkeypatch):
    """A prefix that notes what it was put in front of, and then runs it."""
    log = tmp_path / "isolated.log"
    script = tmp_path / "isolate.sh"
    script.write_text(f'#!/bin/sh\necho "$@" >> {log}\nexec "$@"\n', encoding="utf-8")
    script.chmod(0o755)
    found = ([str(script)], measure.ISOLATED)
    monkeypatch.setattr(measure, "network_isolation", lambda: found)
    return log


def test_every_declared_command_is_given_the_prefix(benched, tmp_path, monkeypatch):
    seen = tmp_path / "seen"
    log = fake_isolation(tmp_path, monkeypatch)

    def lay(root):
        names(root, seen)
        edit(root, 'version = "1.0"', version_cmd("subject"))
        edit(root, CONVERTER, CONVERTER + version_cmd("converter") + "\n")
        edit(root, "[analysis.accuracy]\n", f"[analysis.accuracy]\n{LISTED}\n")

    repo, results = benched(prepare=lay)
    wrapped = log.read_text(encoding="utf-8").splitlines()
    versions = [line for line in wrapped if line.endswith("tools/names.py subject")]
    assert versions and any("names.py converter" in line for line in wrapped)
    assert any("convert.py" in line and "--keep" in line for line in wrapped)
    assert any("envshim" in line and "model.txt" in line for line in wrapped)
    ran_ = seen.read_text(encoding="utf-8").split()
    assert len(ran_) == sum("tools/names.py" in line for line in wrapped)
    before = len(log.read_text(encoding="utf-8").splitlines())
    lock.verify(repo.root, "accuracy", run_version_cmd=True)
    assert len(log.read_text(encoding="utf-8").splitlines()) == before + 1
    meta = json.loads((results / "run.json").read_text(encoding="utf-8"))
    assert meta["network"] == measure.ISOLATED
    kinds = dict.fromkeys(("run", "conversion", "version_cmd"), True)
    assert meta["isolated"] == kinds  # nothing here has a prepare


@pytest.fixture
def required(fresh, tmp_path):
    """A project with a version_cmd that requires isolation."""
    seen = tmp_path / "seen"
    names(fresh.root, seen)
    edit(fresh.root, 'version = "1.0"', version_cmd("subject"))
    listed = 'inclusion_rule = "Runs offline."'
    edit(fresh.root, listed, f"{listed}\n{LISTED}")
    remote = 'remote = "origin"'
    edit(fresh.root, remote, f"{remote}\nrequire_network_isolation = true")
    return fresh, seen


def without(monkeypatch):
    found = ([], measure.NOT_ISOLATED)
    monkeypatch.setattr(measure, "network_isolation", lambda: found)


def test_broken_lock_add_without_the_required_isolation(required, monkeypatch):
    repo, seen = required
    repo.commit("project")
    without(monkeypatch)
    with pytest.raises(lock.LockError, match="requires network isolation"):
        lock.add(repo.root, "speed")
    assert not seen.exists()


def test_broken_verify_and_run_without_the_required_isolation(
    required, tmp_path, monkeypatch, capsys
):
    repo, seen = required
    with monkeypatch.context() as locking:
        fake_isolation(tmp_path, locking)
        commit_lock_push(repo)
    seen.unlink()
    without(monkeypatch)
    verify = ["lock", "verify", "speed", "--root", str(repo.root)]
    assert cli.main([*verify, "--run-version-cmd"]) != 0
    assert "requires network isolation" in capsys.readouterr().err
    with pytest.raises(runner.RunError, match="requires network isolation"):
        go(repo.root, tmp_path, pilot=False)
    assert not seen.exists() and not ran(tmp_path)
    assert cli.main(verify) == 0  # nothing to run: nothing to refuse


def test_the_isolation_of_a_run_is_probed_once(plain, tmp_path, monkeypatch):
    probes = []

    def probe():
        probes.append(1)
        return [], measure.NOT_ISOLATED

    monkeypatch.setattr(measure, "network_isolation", probe)
    go(plain(), tmp_path)
    assert len(probes) == 1


def test_a_locked_run_probes_once(fresh, tmp_path, monkeypatch):
    commit_lock_push(fresh)
    probes = []

    def probe():
        probes.append(1)
        return [], measure.NOT_ISOLATED

    monkeypatch.setattr(measure, "network_isolation", probe)
    go(fresh.root, tmp_path, pilot=False)
    assert len(probes) == 1


def test_each_kind_of_command_is_recorded_as_not_isolated(
    plain, tmp_path, monkeypatch
):
    root = plain()
    edit(root, "timeout_s = 30", 'timeout_s = 30\nprepare = ["python3", "tools/names.py", "p"]')
    names(root, tmp_path / "seen")
    edit(root, 'inclusion_rule = "Runs offline."', f'inclusion_rule = "Runs offline."\n{LISTED}')
    without(monkeypatch)
    go(root, tmp_path)
    meta = json.loads((tmp_path / "results/run.json").read_text(encoding="utf-8"))
    assert meta["isolated"] == {"run": False, "prepare": False}

