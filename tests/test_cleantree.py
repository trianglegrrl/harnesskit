"""What a scored run requires of the working tree."""

import json
from pathlib import Path

import pytest
from test_runner import (  # noqa: F401
    commit_lock_push,
    fake,
    fresh,
    go,
    plain,
    ran,
    scored,
)

from harnesskit import cleantree, declare, lock, runner

TESTS = Path(__file__).parent


def read(broken, name):
    return (TESTS / "broken" / broken / name).read_text(encoding="utf-8").strip()


def plant(root, rel):
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text("", encoding="utf-8")


@pytest.mark.parametrize(
    "broken",
    [
        "run-ignored-beside-parser",
        "run-ignored-beside-wrapper",
        "run-ignored-package",
        "run-ignored-in-src-dir",
        "run-ignored-bytecode",
        "run-ignored-beside-protocol-file",
        "run-ignored-namespace-module",
        "run-ignored-nested-extension",
        "run-ignored-subdir-bytecode",
    ],
)
def test_broken_ignored_file_beside_what_is_hashed(fresh, tmp_path, broken):
    (fresh.root / ".gitignore").write_text(read(broken, "ignore.txt") + "\n", "utf-8")
    commit_lock_push(fresh)
    rel = read(broken, "plant.txt")
    plant(fresh.root, rel)
    with pytest.raises(runner.RunError, match=f"not tracked.*{rel}"):
        go(fresh.root, tmp_path, pilot=False)
    assert not ran(tmp_path) and not (tmp_path / "results").exists()


def test_ignored_files_elsewhere_are_allowed_and_listed(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text(".venv/\ncache/\n", encoding="utf-8")
    declare_ignored(fresh.root, '[".venv"]')
    commit_lock_push(fresh)
    plant(fresh.root, ".venv/lib/__init__.py")
    plant(fresh.root, "cache/blob.bin")
    summary = go(fresh.root, tmp_path, pilot=False)
    assert summary.failed == 0
    assert summary.ignored == (".venv/", "cache/")


def test_a_module_planted_during_the_run_stops_it(fresh, tmp_path, monkeypatch):
    (fresh.root / ".gitignore").write_text("json.py\n", encoding="utf-8")
    fake(fresh.root, "plants")
    commit_lock_push(fresh)
    monkeypatch.setenv("HK_PLANT", str(fresh.root / "json.py"))
    with pytest.raises(runner.RunError, match="not tracked.*json.py"):
        go(fresh.root, tmp_path, pilot=False)
    assert not list((tmp_path / "results").rglob("record.json"))


def test_commits_that_leave_the_hashes_alone_are_fine(scored, tmp_path):
    repo = scored()
    locked_at = repo.git("rev-parse", "HEAD").strip()
    (repo.root / "notes.txt").write_text("", encoding="utf-8")
    repo.commit("a new file")
    head = repo.git("rev-parse", "HEAD").strip()  # not pushed: only the lock must be
    summary = go(repo.root, tmp_path, pilot=False)
    assert summary.failed == 0
    stored = json.loads((summary.results / "run.json").read_text("utf-8"))
    assert (stored["head"], stored["lock_commit"]) == (head, locked_at)


def test_a_lock_not_yet_committed_and_a_log_entry_are_excepted(scored, tmp_path):
    repo = scored()
    plant(repo.root, "harness/locks/other.json")
    assert go(repo.root, tmp_path, pilot=False).failed == 0


def test_a_modified_tracked_file_is_not_clean(scored, tmp_path):
    repo = scored()
    path = repo.root / "data/cohort.sha256"
    other = repo.root / "tools/notes.txt"
    other.write_text("", encoding="utf-8")
    repo.commit("notes")
    other.write_text("x = 1\n", encoding="utf-8")
    with pytest.raises(runner.RunError, match="not clean.*tools/notes.txt"):
        go(repo.root, tmp_path, pilot=False)
    assert path.is_file() and not ran(tmp_path)


def test_broken_lock_commit_that_is_not_in_heads_history(scored, tmp_path):
    repo = scored()
    held = (repo.root / "harness/locks/speed.json").read_bytes()
    repo.git("checkout", "-q", "-b", "other", "HEAD~1")
    (repo.root / "harness/locks").mkdir(exist_ok=True)
    (repo.root / "harness/locks/speed.json").write_bytes(held)
    repo.commit("the lock again, never pushed")
    assert lock.pushed(repo.root, "speed") is False
    with pytest.raises(runner.RunError, match="as of the last fetch; run git fetch origin"):
        go(repo.root, tmp_path, pilot=False)


def test_a_linked_directory_is_importable_too(fresh, tmp_path):
    commit_lock_push(fresh)
    (tmp_path / "elsewhere").mkdir()
    (fresh.root / "helpers").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(runner.RunError, match="helpers"):
        go(fresh.root, tmp_path, pilot=False)


def test_broken_tool_that_commits_while_running(fresh, tmp_path, monkeypatch):
    fake(fresh.root, "commits")
    commit_lock_push(fresh)
    monkeypatch.setenv("HK_REPO", str(fresh.root))
    with pytest.raises(runner.RunError, match="HEAD moved during the run"):
        go(fresh.root, tmp_path, pilot=False)
    assert not list((tmp_path / "results").rglob("record.json"))
    assert not list((tmp_path / "results").rglob("output"))


def test_tracked_means_in_the_commit_not_in_the_index(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text("hidden.py\n", encoding="utf-8")
    commit_lock_push(fresh)
    plant(fresh.root, "hidden.py")
    fresh.git("add", "-f", "hidden.py")
    with pytest.raises(runner.RunError, match="hidden.py"):
        go(fresh.root, tmp_path, pilot=False)


def locked_elsewhere(repo, monkeypatch):
    """Locked without lock add's own search, to see what the run makes of it."""
    with monkeypatch.context() as unsearched:
        unsearched.setattr(cleantree, "importable", lambda *args: [])
        commit_lock_push(repo)


def outside_module(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere/mod.py").write_text("", encoding="utf-8")
    return tmp_path / "elsewhere"


@pytest.mark.parametrize("name", ["helpers", "not-importable"])
def test_broken_tracked_link_to_a_directory_outside(fresh, tmp_path, name, monkeypatch):
    (fresh.root / name).symlink_to(outside_module(tmp_path))
    locked_elsewhere(fresh, monkeypatch)
    with pytest.raises(runner.RunError, match=f"link to a directory.*{name}"):
        go(fresh.root, tmp_path, pilot=False)
    assert not ran(tmp_path)


def test_broken_tracked_link_into_what_is_not_searched(fresh, tmp_path, monkeypatch):
    (fresh.root / ".gitignore").write_text(".hidden/\n", encoding="utf-8")
    plant(fresh.root, ".hidden/mod.py")
    (fresh.root / "helpers").symlink_to(".hidden")
    declare_ignored(fresh.root, '[".hidden"]')
    locked_elsewhere(fresh, monkeypatch)
    with pytest.raises(runner.RunError, match="link to a directory.*helpers"):
        go(fresh.root, tmp_path, pilot=False)


def test_a_tracked_link_to_a_searched_directory_is_fine(fresh, tmp_path):
    (fresh.root / "helpers").symlink_to("trees")
    commit_lock_push(fresh)
    assert go(fresh.root, tmp_path, pilot=False).failed == 0


def declare_ignored(root, value):
    path = root / "harness/bench.toml"
    text = path.read_text(encoding="utf-8")
    old = 'remote = "origin"'
    path.write_text(text.replace(old, f"{old}\nignore_dirs = {value}"), "utf-8")


def test_a_declared_directory_is_not_searched(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text("venv/\n", encoding="utf-8")
    declare_ignored(fresh.root, '["venv"]')
    commit_lock_push(fresh)
    plant(fresh.root, "venv/lib/mod.py")
    assert go(fresh.root, tmp_path, pilot=False).failed == 0


@pytest.mark.parametrize("value", ['["../x"]', '["/usr"]', '["."]', '"venv"'])
def test_broken_ignore_dirs(plain, value):
    root = plain()
    declare_ignored(root, value)
    assert any("ignore_dirs" in p for p in declare.check(root))


def test_broken_ignored_directory_that_holds_tracked_files(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text("mod.py\n", encoding="utf-8")
    plant(fresh.root, "lib/kept.txt")
    declare_ignored(fresh.root, '["lib"]')
    commit_lock_push(fresh)
    plant(fresh.root, "lib/mod.py")
    with pytest.raises(runner.RunError, match="lib/mod.py"):
        go(fresh.root, tmp_path, pilot=False)


def test_broken_tracked_file_link_pointing_outside(fresh, tmp_path, monkeypatch):
    (tmp_path / "outside.py").write_text("", encoding="utf-8")
    (fresh.root / "helper.py").symlink_to(tmp_path / "outside.py")
    locked_elsewhere(fresh, monkeypatch)
    with pytest.raises(runner.RunError, match="link.*helper.py"):
        go(fresh.root, tmp_path, pilot=False)
    assert not ran(tmp_path)


@pytest.mark.parametrize("name", ["helper.py", "deep/er/settings.cfg"])
def test_broken_tracked_file_link_to_an_ignored_file(fresh, tmp_path, name, monkeypatch):
    (fresh.root / ".gitignore").write_text("cache/\n", encoding="utf-8")
    plant(fresh.root, "cache/blob.bin")
    (fresh.root / name).parent.mkdir(parents=True, exist_ok=True)
    (fresh.root / name).symlink_to(fresh.root / "cache/blob.bin")
    locked_elsewhere(fresh, monkeypatch)
    with pytest.raises(runner.RunError, match=f"link.*{name}"):
        go(fresh.root, tmp_path, pilot=False)


def test_broken_ignored_data_link_beside_nothing_hashed(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text("data.cfg\n", encoding="utf-8")
    plant(fresh.root, "notes/kept.txt")
    commit_lock_push(fresh)
    (fresh.root / "notes/data.cfg").symlink_to(tmp_path / "nowhere")
    with pytest.raises(runner.RunError, match="notes/data.cfg"):
        go(fresh.root, tmp_path, pilot=False)


def test_a_tracked_link_to_a_tracked_file_is_fine(fresh, tmp_path):
    (fresh.root / "helper.py").symlink_to("project_bench.py")
    commit_lock_push(fresh)
    assert go(fresh.root, tmp_path, pilot=False).failed == 0


def test_broken_tracked_link_outside_stops_lock_add(fresh, tmp_path):
    (fresh.root / "helpers").symlink_to(outside_module(tmp_path))
    fresh.commit("project")
    with pytest.raises(lock.LockError, match="not tracked by git: helpers"):
        lock.add(fresh.root, "speed")
