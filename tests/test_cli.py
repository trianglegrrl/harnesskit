import os
import subprocess
import sys
from pathlib import Path

import pytest

from harnesskit import cli

TESTS = Path(__file__).parent
NAME = "speed-accuracy"
OLD = str(TESTS / "ok" / "calls" / "old.tsv")
NEW = str(TESTS / "ok" / "calls" / "new.tsv")


# the passing project declares each key that has no effect
UNUSED = "".join(
    f"warning: {where}: '{key}' is recorded but has no effect in 0.1\n"
    for where, key in (
        ("tool betacall", "runtime"),
        ("tool betacall", "ranked_output"),
        ("dataset cohort-thin", "depths"),
        ("dataset cohort-thin", "seeds"),
    )
)

def run(capsys, *args):
    code = cli.main(list(args))
    out, err = capsys.readouterr()
    return code, out, err


def one_line_error(err):
    assert err.startswith("hk: error: ")
    assert err.count("\n") == 1
    return err


def test_bench_check(project, on_path, capsys):
    on_path("java")
    root = str(project())
    code, out, _ = run(capsys, "bench", "check", "--imports", "--root", root)
    assert (code, out) == (0, f"{UNUSED}bench check: ok\n")


def test_bench_check_warns_of_an_absent_launcher(project, on_path, capsys):
    on_path()
    root = str(project())
    code, out, _ = run(capsys, "bench", "check", "--imports", "--root", root)
    warning = "warning: launcher java is not found on PATH\n"
    assert (code, out) == (0, f"{warning}{UNUSED}bench check: ok\n")


def test_bench_check_lists_every_problem(project, capsys):
    root = str(project("run-tool-missing-fields"))
    code, out, _ = run(capsys, "bench", "check", "--imports", "--root", root)
    assert code == 1
    assert sum(line.startswith("tool betacall:") for line in out.splitlines()) == 4
    assert out.endswith("bench check: 0 placeholders, 4 problems\n")


def test_log_check(project, capsys):
    root = str(project())
    assert run(capsys, "log", "check", "--root", root)[:2] == (0, "log check: ok\n")


def test_log_check_fails(project, capsys):
    root = str(project("log-numbering-gap"))
    code, out, _ = run(capsys, "log", "check", "--root", root)
    assert code == 1
    assert "expected number 2" in out


def test_lock_add_and_verify(repo, capsys):
    root = str(repo.root)
    code, out, _ = run(capsys, "lock", "add", NAME, "--root", root)
    assert code == 0
    assert f"harness/locks/{NAME}.json" in out
    code, out, _ = run(capsys, "lock", "verify", NAME, "--root", root, "--rehash")
    assert (code, out) == (0, f"lock {NAME}: ok\npushed: no\n")
    repo.overlay("lock-subject-changed")
    code, out, _ = run(capsys, "lock", "verify", NAME, "--root", root)
    assert code == 1
    assert out.startswith(f"lock {NAME}: differs: subject only\n")
    assert "  subject: artefact_sha256\n" in out


def test_calls_diff_exit_codes(capsys):
    args = ["calls", "diff", OLD, NEW, "--key", "sample"]
    code, out, _ = run(capsys, *args, "--ignore", "runtime")
    assert (code, out) == (0, "2 calls, 0 differ\n")
    code, out, _ = run(capsys, *args)
    assert code == 1
    assert out.startswith("2 calls, 2 differ\n")


@pytest.mark.parametrize(
    "fixture, expected", [("calls-moved-call", 1), ("calls-renamed-sample", 2)]
)
def test_broken_calls_tables(capsys, fixture, expected):
    new = str(TESTS / "broken" / fixture / "new.tsv")
    code, out, err = run(
        capsys, "calls", "diff", OLD, new, "--key", "sample", "--ignore", "a,runtime"
    )
    assert code == 2  # 'a' is in neither table
    code, out, err = run(
        capsys, "calls", "diff", OLD, new, "--key", "sample", "--ignore", "runtime"
    )
    assert code == expected
    if expected == 2:
        assert "samples differ" in one_line_error(err)
    else:
        assert out.startswith("2 calls, 1 differ\n")


@pytest.mark.parametrize(
    "args, message",
    [
        (["bench", "check"], "not found"),
        (["log", "check"], "not found"),
        (["lock", "add", NAME], "not found"),
        (["lock", "verify", NAME], "no lock"),
    ],
)
def test_an_empty_directory_gives_one_line(tmp_path, capsys, args, message):
    code, _, err = run(capsys, *args, "--root", str(tmp_path))
    assert code == 2
    assert message in one_line_error(err)


def test_bad_toml_and_bad_encoding_give_one_line(project, capsys):
    root = project()
    (root / "harness/bench.toml").write_text("[[[", encoding="utf-8")
    code, _, err = run(capsys, "bench", "check", "--root", str(root))
    assert code == 2 and "not valid TOML" in one_line_error(err)
    (root / "METHOD_LOG.md").write_bytes(b"\xff")
    code, _, err = run(capsys, "log", "check", "--root", str(root))
    assert code == 2
    one_line_error(err)


def test_lock_add_outside_git_gives_one_line(project, capsys):
    code, _, err = run(capsys, "lock", "add", NAME, "--root", str(project()))
    assert code == 2
    assert "not a git repository" in one_line_error(err)


def test_as_a_program():
    env = os.environ | {"PYTHONPATH": str(TESTS.parent / "src")}
    command = [sys.executable, "-m", "harnesskit.cli", "calls", "diff", OLD, "absent.tsv"]
    done = subprocess.run(
        [*command, "--key", "sample"], env=env, capture_output=True, text=True
    )
    assert done.returncode == 2
    assert "Traceback" not in done.stderr
    assert "not found" in done.stderr


def test_no_subcommand_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as stopped:
        cli.main(["bench"])
    assert stopped.value.code == 2


def test_lock_add_subject(repo, capsys):
    root = str(repo.root)
    assert run(capsys, "lock", "add", NAME, "--root", root)[0] == 0
    repo.commit("lock")
    repo.overlay("lock-subject-changed")
    repo.commit("fix the subject")
    code, out, _ = run(capsys, "lock", "add", NAME, "--subject", "--root", root)
    assert code == 0
    assert f"harness/locks/{NAME}.2.json" in out


def test_calls_diff_expect(capsys, tmp_path):
    moved = str(TESTS / "broken" / "calls-moved-call" / "new.tsv")
    expected = str(TESTS / "ok" / "calls" / "expected.txt")
    args = ["calls", "diff", OLD, moved, "--key", "sample", "--ignore", "runtime"]
    code, out, _ = run(capsys, *args, "--expect", expected)
    assert code == 0
    assert out.startswith("2 calls, 1 differ\n")
    assert out.endswith("the moved rows are the expected ones\n")
    folder = TESTS / "broken" / "calls-unexpected-move"
    args = ["calls", "diff", OLD, str(folder / "new.tsv"), "--key", "sample"]
    args += ["--ignore", "runtime", "--expect", str(folder / "expected.txt")]
    code, out, _ = run(capsys, *args)
    assert code == 1
    assert "moved but not expected: S2\nexpected but not moved: S3\n" in out
    code, _, err = run(capsys, *args[:-1], str(tmp_path / "absent"))
    assert code == 2
    assert "not found" in one_line_error(err)
