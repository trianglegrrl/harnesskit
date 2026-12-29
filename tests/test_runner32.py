"""Converters and installed tools (SPEC section 1, draft 3.2)."""

import shutil
from pathlib import Path

import pytest
from conftest import Repo
from test_runner import edit, ran

from harnesskit import install, declare, lock, runner
from harnesskit.measure import PortableMeasurer

TESTS = Path(__file__).parent


@pytest.fixture
def made(tmp_path, monkeypatch):
    """The run fixture with an overlay, not under git."""
    monkeypatch.setenv("HK_MARKER", str(tmp_path / "marker"))

    def make(overlay):
        root = tmp_path / "project"
        shutil.copytree(TESTS / "ok" / "run-project", root)
        shutil.copytree(TESTS / "ok" / overlay, root, dirs_exist_ok=True)
        assert declare.check(root) == []
        return root

    return make


def go(root, tmp_path, name="results", pilot=True):
    return runner.run(
        root,
        "speed",
        tmp_path / name,
        pilot=pilot,
        measurer=PortableMeasurer(),
        install=tmp_path / "installs",
    )


def test_a_converter_is_run_once_timed_and_its_version_recorded(made, tmp_path):
    summary = go(made("run-converted"), tmp_path)
    assert summary.failed == 0
    (step,) = summary.preparation
    assert step["what"] == "conversion of cohort-called"
    assert (step["input"], step["converter"]) == ("cohort-called", "caller")
    assert step["tool_version"] == "converter 2.0" and step["wall_s"] > 0


def test_converted_files_must_match_the_manifest(made, tmp_path):
    root = made("run-converted")
    edit(root, "S1", "S9", "data/input.txt")
    with pytest.raises(runner.RunError, match="input.txt: changed"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_broken_converter_that_differs_from_its_hash_is_not_run(made, tmp_path):
    root = made("run-converted")
    shutil.copytree(TESTS / "broken" / "run-converter-changed", root, dirs_exist_ok=True)
    with pytest.raises(runner.RunError, match="convert.py: changed"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_an_installed_tool_runs_from_its_install_directory(made, tmp_path):
    summary = go(made("run-install"), tmp_path)
    assert summary.failed == 0, summary.records[0]["reason"]
    (step,) = summary.preparation
    assert step["reused"] is False
    record = summary.records[0]
    assert record["tool_version"] == "installed 3.1"
    stored = summary.results / "install" / f"{record['install']}.sha256"
    assert "bin/classifier.py" in stored.read_text(encoding="utf-8")


def test_an_install_is_reused_and_shows_the_same_files(made, tmp_path):
    root = made("run-install")
    first, second = go(root, tmp_path, "a"), go(root, tmp_path, "b")
    assert second.preparation[0]["reused"] is True
    assert first.records[0]["install"] == second.records[0]["install"]
    assert first.records[0]["install_sha256"] == second.records[0]["install_sha256"]


def test_broken_install_changed_since_prepare_is_not_run(made, tmp_path):
    root = made("run-install")
    first = go(root, tmp_path, "a")
    (tmp_path / "marker").unlink()
    installed = tmp_path / "installs" / first.records[0]["install"]
    shutil.copy(TESTS / "broken/run-install-tampered/classifier.py", installed / "bin")
    with pytest.raises(runner.RunError, match="installed files changed"):
        go(root, tmp_path, "b")
    assert not ran(tmp_path)


def linked(made, name):
    root = made("run-install")
    shutil.copytree(TESTS / "broken" / name, root, dirs_exist_ok=True)
    return root


def test_broken_file_behind_a_link_of_the_install_changed(made, tmp_path):
    root = linked(made, "run-install-linked-file")
    assert go(root, tmp_path, "a").failed == 0
    (tmp_path / "marker").unlink()
    (root / "tools/shared.py").write_text("SCALE = 2\n", encoding="utf-8")
    with pytest.raises(runner.RunError, match="installed files changed.*remove"):
        go(root, tmp_path, "b")
    assert not ran(tmp_path)


def test_broken_install_that_links_to_a_directory_outside(made, tmp_path):
    root = linked(made, "run-install-linked-directory")
    with pytest.raises(runner.RunError, match="bin/lib: a link to a directory outside"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_links_that_stay_in_the_install_are_followed(tmp_path):
    made_ = tmp_path / "install"
    (made_ / "lib").mkdir(parents=True)
    (made_ / "lib/a.py").write_text("A", encoding="utf-8")
    (made_ / "lib64").symlink_to("lib")
    (made_ / "a.py").symlink_to("lib/a.py")
    (made_ / "gone").symlink_to("nowhere")
    before = install.manifest(made_)
    install.verify(made_, before)
    (made_ / "lib/a.py").write_text("B", encoding="utf-8")
    assert install.manifest(made_) != before


def test_a_scored_run_of_an_installed_subject(made, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    repo = Repo(made("run-install"), tmp_path / "remote.git")
    repo.commit("project")
    lock.add(repo.root, "speed")
    assert lock.verify(repo.root, "speed", run_version_cmd=True).changes == ()
    repo.commit("lock")
    repo.push()
    summary = go(repo.root, tmp_path, pilot=False)
    assert summary.records[0]["tool_version"] == "installed 3.1"
