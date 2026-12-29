"""Shared fixtures: copies of the passing project, with a broken overlay."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).parent


@pytest.fixture(autouse=True, scope="session")
def python3_is_this_python(tmp_path_factory):
    """The fixtures start `python3`: make it the interpreter running the tests,
    whether or not the host has one on PATH."""
    folder = tmp_path_factory.mktemp("python3")
    (folder / "python3").symlink_to(sys.executable)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PATH", f"{folder}{os.pathsep}{os.environ.get('PATH', '')}")
        yield


@pytest.fixture
def project(tmp_path):
    """Copy tests/ok/project, then lay tests/broken/<name> over it."""

    def make(broken: str | None = None) -> Path:
        root = tmp_path / "project"
        shutil.copytree(TESTS / "ok" / "project", root)
        if broken:
            overlay = TESTS / "broken" / broken
            assert overlay.is_dir(), f"no broken fixture named {broken}"
            shutil.copytree(overlay, root, dirs_exist_ok=True)
        return root

    return make


@pytest.fixture
def on_path(tmp_path, monkeypatch):
    """PATH becomes one directory holding stubs of these names and nothing else,
    so that what this machine has installed does not matter."""

    def make(*names: str) -> None:
        folder = tmp_path / "path"
        folder.mkdir()
        for name in names:
            (folder / name).write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            (folder / name).chmod(0o755)
        monkeypatch.setenv("PATH", str(folder))

    return make


class Repo:
    """A throwaway git repository with a bare repository as its remote."""

    def __init__(self, root: Path, remote: Path):
        self.root = root
        self._git(remote.parent, "init", "-q", "--bare", str(remote))
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.org")
        self.git("remote", "add", "origin", str(remote))

    @staticmethod
    def _git(cwd: Path, *args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
        )
        return done.stdout

    def git(self, *args: str) -> str:
        return self._git(self.root, *args)

    def commit(self, message: str = "change") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def push(self) -> None:
        self.git("push", "-q", "origin", "main")

    def overlay(self, name: str) -> None:
        shutil.copytree(TESTS / "broken" / name, self.root, dirs_exist_ok=True)


@pytest.fixture
def repo(project, tmp_path, monkeypatch):
    """The ok project, committed and pushed, with no user or system git config."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    made = Repo(project(), tmp_path / "remote.git")
    made.commit("project")
    made.push()
    return made


@pytest.fixture
def benched(tmp_path, monkeypatch):
    """The scoring project: committed, locked, pushed and run for the record."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def make(*broken: str, pilot: bool = False, prepare=None):
        from harnesskit import lock, runner
        from harnesskit.measure import PortableMeasurer

        root = tmp_path / "project"
        shutil.copytree(TESTS / "ok" / "score-project", root)
        for name in broken:
            assert (TESTS / "broken" / name).is_dir()
            shutil.copytree(TESTS / "broken" / name, root, dirs_exist_ok=True)
        if prepare:
            prepare(root)
        repo = Repo(root, tmp_path / "remote.git")
        repo.commit("project")
        lock.add(root, "accuracy")
        repo.commit("lock")
        repo.push()
        results = tmp_path / "results"
        runner.run(root, "accuracy", results, pilot=pilot, measurer=PortableMeasurer())
        return repo, results

    return make
