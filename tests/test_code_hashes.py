"""Every tracked Python file is in one of the lock's two hashes, so no import
can reach code that no hash holds."""

import importlib.util
import json
import py_compile
import shutil
import sys

import pytest
from conftest import TESTS
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fresh,
    go,
    plain,
    ran,
)

from harnesskit import cli, declare, export, lock, runner, score

REMOTE = 'remote = "origin"'
USES_HELPER = "import helper  # noqa: F401\n"


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def parser_uses_helper(root):
    write(root, "helper.py", "SCALE = 1\n")
    parser = root / "project_bench.py"
    parser.write_text(USES_HELPER + parser.read_text("utf-8"), encoding="utf-8")


def locked_record(root):
    (path,) = (root / "harness/locks").glob("*.json")
    return json.loads(path.read_text(encoding="utf-8"))


def verify(root, name="speed"):
    return lock.verify(root, name)


@pytest.fixture
def locked(fresh):
    """The run project with a helper its parser imports, a tool of its own
    package, a test and a harness module; committed and locked."""
    parser_uses_helper(fresh.root)
    write(fresh.root, "tests/test_thing.py", "X = 1\n")
    write(fresh.root, "harness/rules.py", "X = 1\n")
    commit_lock_push(fresh)
    return fresh


def test_each_tracked_python_file_is_in_one_hash(locked):
    record = locked_record(locked.root)
    protocol_files = set(record["protocol"]["files"])
    code = set(record["subject"]["repository_code"])
    tracked = locked.git("ls-files", "--", "*.py").split()
    assert set(tracked) <= protocol_files | code and not protocol_files & code
    assert "harness/rules.py" in protocol_files and "project_bench.py" in protocol_files
    assert {"helper.py", "tests/test_thing.py", "tools/classifier.py"} & code >= {
        "helper.py",
        "tests/test_thing.py",
    }
    assert verify(locked.root).changes == ()


def test_broken_helper_committed_after_the_lock(locked, capsys):
    write(locked.root, "helper.py", "SCALE = 2\n")
    locked.commit("helper")
    code = cli.main(["lock", "verify", "speed", "--root", str(locked.root)])
    assert code == 1 and "subject: helper.py" in capsys.readouterr().out


def test_broken_test_file_edited_is_the_subject_not_the_protocol(locked):
    write(locked.root, "tests/test_thing.py", "X = 2\n")
    found = verify(locked.root)
    assert found.subject_changes == ("tests/test_thing.py",)
    assert found.protocol_changes == ()


def test_broken_harness_module_edited_is_the_protocol(locked):
    write(locked.root, "harness/rules.py", "X = 2\n")
    assert verify(locked.root).protocol_changes == ("harness/rules.py",)


def test_broken_python_file_added_and_removed(locked):
    write(locked.root, "new_one.py", "X = 1\n")
    (locked.root / "tests/test_thing.py").unlink()
    locked.commit("moved")
    changes = verify(locked.root).subject_changes
    assert changes == ("new_one.py", "tests/test_thing.py")


def test_protocol_code_names_the_directories(fresh):
    write(fresh.root, "lib/rules.py", "X = 1\n")
    write(fresh.root, "harness/other.py", "X = 1\n")
    edit(fresh.root, REMOTE, f'{REMOTE}\nprotocol_code = ["lib"]')
    commit_lock_push(fresh)
    record = locked_record(fresh.root)
    assert "lib/rules.py" in record["protocol"]["files"]
    assert "harness/other.py" in record["subject"]["repository_code"]


@pytest.mark.parametrize("value", ['"lib"', '["/lib"]', '["../lib"]'])
def test_broken_protocol_code(plain, value):
    root = plain()
    edit(root, REMOTE, f"{REMOTE}\nprotocol_code = {value}")
    assert any("protocol_code" in p for p in declare.check(root))


def test_compiled_files_that_are_tracked_are_hashed(fresh):
    write(fresh.root, "native.so", "not really")
    write(fresh.root, "old.pyc", "not really")
    commit_lock_push(fresh)
    code = locked_record(fresh.root)["subject"]["repository_code"]
    assert {"native.so", "old.pyc"} <= set(code)


def test_broken_tracked_file_below_an_ignored_directory_edited(fresh):
    write(fresh.root, "vendor/thing.py", "X = 1\n")
    edit(fresh.root, REMOTE, f'{REMOTE}\nignore_dirs = ["vendor"]')
    commit_lock_push(fresh)
    record = locked_record(fresh.root)
    assert "vendor/thing.py" in record["subject"]["repository_code"]
    write(fresh.root, "vendor/thing.py", "X = 2\n")
    assert verify(fresh.root).subject_changes == ("vendor/thing.py",)


def test_a_module_beside_a_package_of_its_name_is_hashed_too(fresh):
    shutil.copytree(
        TESTS / "broken/imports-package-beside-module", fresh.root, dirs_exist_ok=True
    )
    commit_lock_push(fresh)
    record = locked_record(fresh.root)
    assert "project_bench/__init__.py" in record["protocol"]["files"]
    assert "project_bench.py" in record["subject"]["repository_code"]


def test_broken_version_cmd_over_changed_repository_code(fresh):
    write(fresh.root, "helper.py", "SCALE = 1\n")
    write(fresh.root, "tools/names.py", "print('1.0')\n")
    edit(fresh.root, 'version = "1.0"', 'version_cmd = ["python3", "tools/names.py"]')
    listed = 'inclusion_rule = "Runs offline."'
    edit(fresh.root, listed, listed + '\nprotocol_files = ["tools/names.py"]')
    commit_lock_push(fresh)
    write(fresh.root, "helper.py", "SCALE = 2\n")
    with pytest.raises(lock.LockError, match="version_cmd not run.*helper.py"):
        lock.verify(fresh.root, "speed", run_version_cmd=True)


@pytest.mark.parametrize("stage", [score.score, export.export])
def test_broken_helper_edited_and_not_committed(benched, stage):
    repo, results = benched(prepare=parser_uses_helper)
    write(repo.root, "helper.py", "SCALE = 2\n")
    error = export.ExportError if stage is export.export else score.ScoreError
    with pytest.raises(error, match="stale.*helper.py"):
        stage(repo.root, "accuracy", results)


@pytest.mark.parametrize("stage", [score.score, export.export])
def test_broken_untracked_module(benched, stage):
    repo, results = benched()
    write(repo.root, "tools/sneaked.py", "X = 1\n")
    error = export.ExportError if stage is export.export else score.ScoreError
    with pytest.raises(error, match="sneaked.py"):
        stage(repo.root, "accuracy", results)


def test_an_untracked_note_does_not_stop_the_export(benched):
    repo, results = benched()
    write(repo.root, "notes.txt", "to do\n")
    assert export.export(repo.root, "accuracy", results)


def test_broken_untracked_module_stops_lock_add(fresh):
    write(fresh.root, ".gitignore", "sneaked.py\n")
    fresh.commit("project")
    write(fresh.root, "sneaked.py", "X = 1\n")
    with pytest.raises(lock.LockError, match="sneaked.py"):
        lock.add(fresh.root, "speed")


def test_a_planted_bytecode_cache_has_no_effect(plain, tmp_path):
    root = plain()
    helper = write(root, "cached_helper.py", "SCALE = 1\n")
    other = write(tmp_path, "other.py", "SCALE = 99\n")
    mode = py_compile.PycInvalidationMode.UNCHECKED_HASH  # believed as it is
    cached = importlib.util.cache_from_source(str(helper))
    py_compile.compile(str(other), cfile=cached, invalidation_mode=mode)
    before = sys.pycache_prefix, sys.dont_write_bytecode
    with declare.importing_from(root):
        assert importlib.import_module("cached_helper").SCALE == 1
    assert (sys.pycache_prefix, sys.dont_write_bytecode) == before


def test_broken_helper_edited_before_a_scored_run(locked, tmp_path):
    write(locked.root, "helper.py", "SCALE = 2\n")
    with pytest.raises(runner.RunError, match="helper.py"):
        go(locked.root, tmp_path, pilot=False)
    assert not ran(tmp_path)


def importing(plain):
    """The run project with a parser that leaves a mark when imported."""
    root = plain()
    overlay = TESTS / "broken/imports-runs-nothing"
    shutil.copytree(overlay, root, dirs_exist_ok=True)
    return root


def test_bench_check_does_not_import_unless_asked(plain):
    root = importing(plain)
    assert cli.main(["bench", "check", "--root", str(root)]) == 0
    assert not (root / "helper-ran").exists()
    assert cli.main(["bench", "check", "--imports", "--root", str(root)]) == 0
    assert (root / "helper-ran").exists()


def test_imports_are_not_checked_over_a_broken_declaration(plain, capsys):
    root = importing(plain)
    edit(root, "timeout_s = 30", "timeout_s = 0")
    assert cli.main(["bench", "check", "--imports", "--root", str(root)]) == 1
    assert "imports not checked" in capsys.readouterr().out
    assert not (root / "helper-ran").exists()


def test_broken_lock_add_over_a_parser_that_cannot_be_imported(fresh):
    write(fresh.root, "project_bench.py", "import no_such_module\n")
    fresh.commit("project")
    with pytest.raises(lock.LockError, match="no_such_module"):
        lock.add(fresh.root, "speed")
