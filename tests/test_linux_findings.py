"""What the first run on Linux showed: a machine may have no java, and may not
let an ordinary user cut the network."""

import json
import shutil

import pytest
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fresh,
    go,
    plain,
    ran,
)

from harnesskit import cli, commands, declare, export, launch, lock, measure
from harnesskit import pipeline, runner

SYSCTL = "kernel.apparmor_restrict_unprivileged_userns"


def no_launcher(name):
    raise commands.LauncherError(f"launcher {name} is not found on PATH")


def test_broken_launcher_missing_at_run_time_is_a_run_error(tmp_path, monkeypatch):
    monkeypatch.setattr(commands, "launcher", no_launcher)
    rules = pipeline.Rules({"java": ("-jar",)}, frozenset({"x.jar"}))
    (tmp_path / "x.jar").write_text("", encoding="utf-8")
    with pytest.raises(runner.RunError, match="launcher java is not found"):
        launch.argv_for(tmp_path, ("java", "-jar", "x.jar"), {}, rules)


def test_a_missing_launcher_is_a_warning_at_check_time(plain, monkeypatch, capsys):
    root = plain()
    monkeypatch.setattr(commands.shutil, "which", lambda name: None)
    assert cli.main(["bench", "check", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "warning: launcher python3 is not found on PATH" in out


@pytest.mark.parametrize(
    "platform, found, sysctl, why",
    [
        ("linux", "/usr/bin/unshare", "1\n", SYSCTL),
        ("linux", "/usr/bin/unshare", "0\n", "unshare -rn"),
        ("linux", None, "", "not found"),
        ("darwin", None, "", "darwin"),
    ],
)
def test_why_the_network_is_not_isolated(platform, found, sysctl, why):
    said = measure.isolation_reason(platform, lambda name: found, lambda: sysctl)
    assert why in said
    assert (SYSCTL in said) == (why == SYSCTL)


def isolation(monkeypatch, label):
    monkeypatch.setattr(measure, "network_isolation", lambda: ([], label))


def test_a_run_that_is_not_isolated_says_why_and_records_it(
    plain, tmp_path, monkeypatch, capsys
):
    isolation(monkeypatch, measure.NOT_ISOLATED)
    monkeypatch.setattr(measure, "isolation_reason", lambda: "because of this")
    results = tmp_path / "results"
    argv = ["bench", "run", "speed", "--pilot", "--root", str(plain())]
    assert cli.main([*argv, "--results", str(results)]) == 0
    assert capsys.readouterr().out.count("network not isolated: because of this") == 1
    meta = json.loads((results / "run.json").read_text(encoding="utf-8"))
    assert meta["network"] == measure.NOT_ISOLATED


def require_isolation(root, value="true"):
    remote = 'remote = "origin"'
    edit(root, remote, f"{remote}\nrequire_network_isolation = {value}")


def test_broken_scored_run_where_isolation_is_required(fresh, tmp_path, monkeypatch):
    require_isolation(fresh.root)
    commit_lock_push(fresh)
    isolation(monkeypatch, measure.NOT_ISOLATED)
    with pytest.raises(runner.RunError, match="requires network isolation"):
        go(fresh.root, tmp_path, pilot=False)
    assert not ran(tmp_path) and not (tmp_path / "results").exists()


def test_broken_require_network_isolation_that_is_not_a_bool(plain):
    root = plain()
    require_isolation(root, '"yes"')
    assert any("require_network_isolation" in p for p in declare.check(root))


def test_broken_requirement_dropped_after_the_lock(fresh):
    require_isolation(fresh.root)
    commit_lock_push(fresh)
    edit(fresh.root, "require_network_isolation = true", "")
    with pytest.raises(lock.LockError, match="bench.toml"):
        changes = lock.verify(fresh.root, "speed").changes
        raise lock.LockError(", ".join(changes))


def not_isolated(results):
    record = next(results.glob("runs/*/record.json"))
    data = json.loads(record.read_text(encoding="utf-8"))
    record.write_text(json.dumps(data | {"network": measure.NOT_ISOLATED}), "utf-8")


@pytest.mark.parametrize("required", [False, True])
def test_export_and_a_run_that_was_not_isolated(benched, required):
    def lay(root):
        if required:
            require_isolation(root)

    with pytest.MonkeyPatch.context() as isolated:
        isolation(isolated, "isolated")
        repo, results = benched(prepare=lay)
    not_isolated(results)
    if required:
        with pytest.raises(export.ExportError, match="requires network isolation"):
            export.export(repo.root, "accuracy", results)
        return
    document = export.export(repo.root, "accuracy", results)
    assert measure.NOT_ISOLATED in document["network"]
