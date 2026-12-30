"""Declarations still being drafted: one placeholder is one placeholder, and an
unscored run needs no no-call limit (issues 4 to 7)."""

import shutil

import pytest
from conftest import TESTS
from test_runner import go, use

from harnesskit import cli, declare, hashing, runner

LIMIT = 'analysis speed-accuracy: max_no_call = "TODO: choose after the unscored run"'
MANIFEST = (
    'tool subject: artefact.manifest = "TODO: list the files of the release"'
)


def run_project(tmp_path, broken):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    use(root, broken)
    return root


def test_broken_a_placeholder_limit_is_a_placeholder_and_no_problem(project):
    loaded = declare.load(project("max-no-call-placeholder"))
    assert loaded.placeholders == (LIMIT,)
    assert loaded.problems == ()


def test_a_placeholder_limit_leaves_the_imports_checked(project, capsys):
    root = project("max-no-call-placeholder")
    code = cli.main(["bench", "check", "--imports", "--root", str(root)])
    out = capsys.readouterr().out
    assert "imports not checked" not in out
    assert code == 1 and "bench check: 1 placeholders, " in out


def test_a_limit_declared_nowhere_is_still_a_problem(project):
    said = "config alphacall-vcf: no 'max_no_call' here or in analysis speed-accuracy"
    assert said in declare.check(project("no-no-call-limit"))


def test_broken_a_directory_artefact_awaiting_its_manifest_is_one_placeholder(
    tmp_path,
):
    loaded = declare.load(
        run_project(tmp_path, "directory-artefact-manifest-placeholder")
    )
    assert loaded.placeholders == (MANIFEST,)
    assert loaded.problems == ()


def test_the_same_directory_artefact_with_its_manifest_has_no_problem(tmp_path):
    root = run_project(tmp_path, "directory-artefact-manifest-placeholder")
    lines = [
        f"{hashing.sha256_file(root / 'tools' / name)}  {name}\n"
        for name in ("classifier.py", "model.txt")
    ]
    (root / "data/tools.sha256").write_text("".join(lines), encoding="utf-8")
    bench = root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    assert "TODO: list the files of the release" in text
    bench.write_text(
        text.replace("TODO: list the files of the release", "data/tools.sha256"),
        encoding="utf-8",
    )
    loaded = declare.load(root)
    assert (loaded.problems, loaded.placeholders) == ((), ())


def test_a_file_outside_the_awaited_manifest_directory_is_still_unhashed(tmp_path):
    root = run_project(tmp_path, "directory-artefact-manifest-placeholder")
    (root / "extra.py").write_text("", encoding="utf-8")
    bench = root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    bench.write_text(
        text.replace('"{artefact_dir}/model.txt"', '"extra.py"'), encoding="utf-8"
    )
    assert declare.load(root).problems == (
        "tool subject: run names extra.py, which is not hashed",
    )


def test_broken_a_pilot_with_no_limit_runs_and_flags_no_no_call(tmp_path):
    root = run_project(tmp_path, "run-pilot-no-limit")
    summary = go(root, tmp_path)
    assert [r["status"] for r in summary.records] == ["ok", "ok"]
    assert [(r["rows"], r["no_calls"]) for r in summary.records] == [(3, 3), (3, 3)]
    assert [r["flags"] for r in summary.records] == [[], []]


def test_a_pilot_with_no_limit_prints_each_no_call_share(tmp_path, capsys):
    root = run_project(tmp_path, "run-pilot-no-limit")
    args = ["bench", "run", "speed", "--pilot", "--root", str(root)]
    assert cli.main([*args, "--results", str(tmp_path / "results")]) == 0
    out = capsys.readouterr().out
    assert out.count("no-call share 1.00") == 2
    assert "no max_no_call is declared: no run is flagged for no-calls" in out


def test_a_pilot_with_a_placeholder_limit_runs(tmp_path):
    root = run_project(tmp_path, "run-pilot-no-limit")
    bench = root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    old = 'inclusion_rule = "Runs offline."\n'
    assert old in text
    bench.write_text(
        text.replace(old, old + 'max_no_call = "TODO: after the pilot"\n'),
        encoding="utf-8",
    )
    assert [r["flags"] for r in go(root, tmp_path).records] == [[], []]


def test_a_pilot_with_no_limit_still_flags_failed_samples_and_other_problems(
    tmp_path,
):
    root = run_project(tmp_path, "run-pilot-no-limit")
    bench = root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    bench.write_text(text.replace("threads = 1\n", ""), encoding="utf-8")
    with pytest.raises(runner.RunError, match="'threads' is required"):
        go(root, tmp_path)


def test_a_pilot_with_a_limit_still_flags(tmp_path):
    root = run_project(tmp_path, "run-pilot-all-no-calls")
    flags = [r["flags"] for r in go(root, tmp_path).records]
    assert flags == [["no-call share 1.00 is over max_no_call 0.2"]] * 2


def test_a_scored_run_with_no_limit_is_refused(tmp_path):
    root = run_project(tmp_path, "run-pilot-no-limit")
    with pytest.raises(runner.RunError, match="no 'max_no_call' here or in analysis"):
        go(root, tmp_path, pilot=False)


def test_a_derived_dataset_needs_neither_depths_nor_seeds(project):
    root = project()
    bench = root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    old = "depths = [0.5, 1]\nseeds = [1, 2]\n"
    assert old in text
    bench.write_text(text.replace(old, ""), encoding="utf-8")
    loaded = declare.load(root)
    assert (loaded.problems, loaded.placeholders) == ((), ())
