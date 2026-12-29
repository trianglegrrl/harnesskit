"""The runner against fake tools (SPEC sections 3 and 4)."""

import json
import shutil
import time
from pathlib import Path

import pytest
from conftest import Repo

from harnesskit import cli, declare, hashing, lock, runner
from harnesskit.measure import PortableMeasurer

TESTS = Path(__file__).parent
BENCH = "harness/bench.toml"


def use(root, broken):
    """Lay a broken run fixture over the project; tool.txt names the fake."""
    folder = TESTS / "broken" / broken
    assert folder.is_dir()
    shutil.copytree(folder, root, dirs_exist_ok=True)
    if (folder / "tool.txt").is_file():
        name = (folder / "tool.txt").read_text(encoding="utf-8").strip()
        fake(root, name)
        (root / "tool.txt").unlink()


def fake(root, name):
    shutil.copy(TESTS / "tools" / f"{name}.py", root / "tools/classifier.py")


def edit(root, old, new, rel=BENCH):
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new), encoding="utf-8")


@pytest.fixture
def plain(tmp_path, monkeypatch):
    """The run fixture, not under git; returns a maker."""
    monkeypatch.setenv("HK_MARKER", str(tmp_path / "marker"))

    def make(broken=None):
        root = tmp_path / "project"
        shutil.copytree(TESTS / "ok" / "run-project", root)
        if broken:
            use(root, broken)
        assert declare.check(root) == []
        return root

    return make


def go(root, tmp_path, pilot=True, name="results"):
    results = tmp_path / name
    return runner.run(root, "speed", results, pilot=pilot, measurer=PortableMeasurer())


def ran(tmp_path):
    return (tmp_path / "marker").exists()


def text_under(folder):
    return "".join(
        p.read_bytes().decode("utf-8", "replace") for p in folder.rglob("*") if p.is_file()
    )


@pytest.fixture
def scored(plain, tmp_path, monkeypatch):
    """Committed, locked and pushed."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def make(broken=None):
        repo = Repo(plain(broken), tmp_path / "remote.git")
        repo.commit("project")
        lock.add(repo.root, "speed")
        repo.commit("lock")
        repo.push()
        return repo

    return make


def test_a_scored_run_records_every_field(scored, tmp_path):
    repo = scored()
    summary = go(repo.root, tmp_path, pilot=False)
    assert (summary.failed, summary.flagged, len(summary.records)) == (0, 0, 2)
    stored = json.loads((repo.root / "harness/locks/speed.json").read_text("utf-8"))
    for number, record in enumerate(summary.records, start=1):
        assert record["status"] == "ok"
        assert record["order"] == number and record["repetition"] == number
        assert record["protocol_hash"] == stored["protocol"]["hash"]
        assert record["subject_hash"] == stored["subject"]["hash"]
        assert record["lock_commit"] == repo.git("rev-parse", "HEAD").strip()
        assert record["command"][-1].endswith("output")
        assert record["pilot"] is False and record["page_cache_dropped"] is False
        assert record["exit_status"] == 0 and record["threads"] == 1
        for key in ("started", "wall_s", "cpu_s", "peak_bytes", "machine", "cores"):
            assert record[key], key
        assert record["artefact_sha256"] and record["input_sha256"]
        assert record["network"] in ("isolated", "network not isolated")
        assert record["tool_version"] == "1.0"
        assert (record["no_calls"], record["failed_samples"], record["rows"]) == (0, 0, 3)
    files = sorted(p.name for p in (tmp_path / "results").rglob("record.json"))
    assert files == ["record.json", "record.json"]
    assert "CALL-A" in text_under(tmp_path / "results")


def test_broken_pilot_on_a_dataset_not_pilot_only_keeps_no_calls(plain, tmp_path):
    root = plain("run-pilot-leaking-tool")
    summary = go(root, tmp_path)
    assert (summary.failed, len(summary.records)) == (0, 2)
    assert "CALL-" not in text_under(tmp_path / "results")
    assert "CALL-" not in text_under(root / "data")
    record = summary.records[0]
    assert (record["rows"], record["exit_status"], record["pilot"]) == (3, 0, True)
    assert record["wall_s"] and record["peak_bytes"]
    assert (record["calls"], record["no_calls"]) == (3, 0)
    assert record["lock_commit"] is None


def test_a_pilot_on_a_pilot_only_dataset_keeps_calls(plain, tmp_path):
    root = plain()
    edit(root, "public = true", "public = true\npilot_only = true")
    go(root, tmp_path)
    calls = list((tmp_path / "results").rglob("calls.tsv"))
    assert len(calls) == 2
    assert "S1\tcall\tCALL-A" in calls[0].read_text("utf-8")


def test_broken_all_no_calls_is_flagged_not_passed(plain, tmp_path):
    root = plain("run-all-no-calls")
    edit(root, "public = true", "public = true\npilot_only = true")
    summary = go(root, tmp_path)
    assert (summary.failed, summary.flagged) == (0, 2)
    assert summary.records[0]["flags"] == ["no-call share 1.00 is over max_no_call 0.2"]
    assert summary.records[0]["exit_status"] == 0


@pytest.mark.parametrize(
    "broken, reason",
    [
        ("run-renamed-sample", "missing: S3; 1 unknown id(s)"),
        ("run-truncated-output", "missing: S2, S3"),
        ("run-timeout", "timed out after 1 s"),
    ],
)
def test_broken_runs_are_recorded_as_failed(scored, tmp_path, broken, reason):
    summary = go(scored(broken).root, tmp_path, pilot=False)
    assert summary.failed == 2
    assert reason in summary.records[0]["reason"]
    assert len(list((tmp_path / "results").rglob("record.json"))) == 2


def test_a_timeout_kills_the_whole_process_group(plain, tmp_path, monkeypatch):
    monkeypatch.setenv("HK_LATE", str(tmp_path / "late"))
    root = plain("run-timeout")
    edit(root, "repetitions = 2", "repetitions = 1")
    assert go(root, tmp_path).failed == 1
    time.sleep(3.5)
    assert not (tmp_path / "late").exists()


def test_a_non_pilot_failure_reason_names_no_sample(plain, tmp_path):
    summary = go(plain("run-renamed-sample"), tmp_path)
    reason = summary.records[0]["reason"]
    assert reason == "sample ids differ: missing: S3; 1 unknown id(s)"


def test_broken_hash_mismatch_executes_nothing(plain, tmp_path):
    root = plain()
    use(root, "run-hash-mismatch")
    with pytest.raises(runner.RunError, match="tools/model.txt: changed"):
        go(root, tmp_path)
    assert not ran(tmp_path) and not (tmp_path / "results").exists()


def test_broken_artefact_changed_between_repetitions_stops_the_run(plain, tmp_path):
    root = plain("run-self-modifying-artefact")
    with pytest.raises(runner.RunError, match="changed since the run began"):
        go(root, tmp_path)
    # caught when the tool exits, before its first output is parsed or recorded
    assert not list((tmp_path / "results").rglob("record.json"))


def test_a_changed_resource_executes_nothing(plain, tmp_path):
    root = plain()
    edit(root, 'terms = "MIT"', 'terms = "MIT"\nresources = [ { id = "lib", path = "tools/model.txt", sha256 = "' + "0" * 64 + '" } ]')
    with pytest.raises(runner.RunError, match="changed"):
        go(root, tmp_path)
    assert not ran(tmp_path)


@pytest.mark.parametrize("public, name", [("run-non-public-inside-repo", "project/results")])
def test_broken_non_public_results_inside_the_repository(plain, tmp_path, public, name):
    root = plain(public)
    with pytest.raises(runner.RunError, match="not public.*inside the repository"):
        go(root, tmp_path, name=name)
    assert not ran(tmp_path) and not (root / "results").exists()


def test_public_results_may_be_inside_and_are_never_overwritten(plain, tmp_path):
    root = plain()
    go(root, tmp_path, name="project/results")
    with pytest.raises(runner.RunError, match="already exists"):
        go(root, tmp_path, name="project/results")


def test_broken_scored_run_with_an_unpushed_lock(scored, tmp_path):
    repo = scored()
    use(repo.root, "run-unpushed-lock")
    repo.commit("log entry 2")
    lock.add(repo.root, "speed.2")
    repo.commit("lock 2")
    with pytest.raises(runner.RunError, match="not on a remote-tracking branch"):
        go(repo.root, tmp_path, pilot=False)
    assert not ran(tmp_path) and not (tmp_path / "results").exists()


def test_broken_scored_run_with_a_dirty_tree(scored, tmp_path):
    repo = scored()
    use(repo.root, "run-dirty-tree")
    with pytest.raises(runner.RunError, match="working tree is not clean.*notes.txt"):
        go(repo.root, tmp_path, pilot=False)
    assert not ran(tmp_path)


def test_a_scored_run_needs_a_lock_that_verifies(scored, plain, tmp_path):
    repo = scored()
    edit(repo.root, "timeout_s = 30", "timeout_s = 31")
    repo.commit("changed protocol")
    with pytest.raises(runner.RunError, match="does not verify.*bench.toml"):
        go(repo.root, tmp_path, pilot=False)
    (repo.root / "harness/locks/speed.json").unlink()
    repo.commit("no lock")
    with pytest.raises(runner.RunError, match="no lock"):
        go(repo.root, tmp_path, pilot=False)
    assert not ran(tmp_path)


def test_placeholders_block_a_scored_run_and_a_pilot_that_needs_them(plain, tmp_path):
    root = plain()
    edit(root, '"{artefact}", "{input}"', '"TODO", "{input}"')
    with pytest.raises(runner.RunError, match="placeholder"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def per_sample(root):
    edit(root, "timeout_s = 30", 'timeout_s = 30\ninvocation = "per-sample"')
    edit(root, 'manifest = "data/cohort.sha256"\n\n[[config]]', 'manifest = "data/per.sha256"\nsample_files = "data/files.tsv"\n\n[[config]]')
    edit(root, "public = true", "public = true\npilot_only = true")


def test_broken_one_sample_crashing_is_a_failed_sample(plain, tmp_path):
    root = plain("run-crash-one-sample")
    per_sample(root)
    summary = go(root, tmp_path)
    record = summary.records[0]
    assert (summary.failed, summary.flagged) == (0, 2)
    assert (record["failed_samples"], record["no_calls"], record["rows"]) == (1, 0, 3)
    assert record["flags"] == ["failed share 0.33 is over max_failed 0.0"]


def test_every_sample_crashing_is_a_failed_run(plain, tmp_path):
    root = plain("run-crash-one-sample")
    per_sample(root)
    edit(root, "if \"S2\" in samples:", "if samples:", "tools/classifier.py")
    assert go(root, tmp_path).failed == 2


@pytest.mark.parametrize("kind", ["stdout", "directory"])
def test_other_kinds_of_output(plain, tmp_path, kind):
    root = plain()
    fake(root, kind)
    edit(root, "timeout_s = 30", f'timeout_s = 30\noutput = "{kind}"')
    if kind == "stdout":
        edit(root, ', "{output}"]', "]")
    summary = go(root, tmp_path)
    assert (summary.failed, summary.records[0]["rows"]) == (0, 3)


def test_a_tool_that_writes_nothing_fails(plain, tmp_path):
    root = plain()
    edit(root, '"{input}", "{output}"]', '"{input}", "{output}.elsewhere"]')
    assert "wrote no output" in go(root, tmp_path).records[0]["reason"]


def test_a_parser_that_raises_fails_the_run(plain, tmp_path):
    root = plain()
    edit(root, "files = sorted", "raise ValueError('bad CALL-A')\n    files = sorted", "project_bench.py")
    summary = go(root, tmp_path)
    assert summary.records[0]["reason"] == "parser raised ValueError"


def test_stochastic_repetitions_are_all_kept_and_counted(plain, tmp_path):
    root = plain()
    fake(root, "stochastic")
    edit(root, "timeout_s = 30", "timeout_s = 30\nstochastic = true")
    edit(root, "public = true", "public = true\npilot_only = true")
    summary = go(root, tmp_path)
    assert summary.stochastic == {"main": 1}
    assert len(list((tmp_path / "results").rglob("calls.tsv"))) == 2


def test_two_children_are_not_a_publishable_figure(plain, tmp_path):
    root = plain()
    fake(root, "children")
    edit(root, "repetitions = 2", "repetitions = 1")
    record = go(root, tmp_path).records[0]
    assert (record["publishable"], record["memory_method"]) == (False, "largest-process")
    assert 80 * 2**20 < record["peak_bytes"] < 140 * 2**20  # one child, not both


PREPARE = '''import pathlib, shutil, sys
shutil.copy(sys.argv[1], pathlib.Path(sys.argv[2]) / "installed.txt")
'''


def test_prepare_runs_once_and_is_timed_apart(plain, tmp_path):
    root = plain()
    (root / "tools/prepare.py").write_text(PREPARE, encoding="utf-8")
    edit(root, 'inclusion_rule = "Runs offline."', 'inclusion_rule = "Runs offline."\nprotocol_files = ["tools/prepare.py"]')
    edit(root, "timeout_s = 30", 'timeout_s = 30\nprepare = ["python3", "tools/prepare.py", "{artefact}", "{work}"]')
    edit(root, '"{artefact}", "{input}"', '"{work}/installed.txt", "{input}"')
    summary = go(root, tmp_path)
    assert summary.failed == 0
    (step,) = summary.preparation
    assert step["what"] == "prepare of tool-subject" and step["wall_s"] > 0


def test_a_failed_prepare_fails_every_run_of_it(plain, tmp_path):
    root = plain()
    edit(root, "timeout_s = 30", 'timeout_s = 30\nprepare = ["python3", "tools/fail.py"]')
    (root / "tools/fail.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
    edit(root, 'inclusion_rule = "Runs offline."', 'inclusion_rule = "Runs offline."\nprotocol_files = ["tools/fail.py"]')
    summary = go(root, tmp_path)
    assert summary.failed == 2 and "prepare failed" in summary.records[0]["reason"]
    assert not ran(tmp_path)


def test_docker_cannot_be_measured(plain, tmp_path):
    root = plain()
    edit(root, 'run = ["python3",', 'run = ["docker",')
    edit(root, "python3 = []", "python3 = []\ndocker = []")
    assert any("launcher docker is not one hk knows" in p for p in declare.check(root))
    with pytest.raises(runner.RunError, match="bench check"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_cli_exit_codes(scored, tmp_path, capsys):
    repo = scored()
    args = ["bench", "run", "speed", "--root", str(repo.root), "--results"]
    assert cli.main([*args, str(tmp_path / "a")]) == 0
    assert "main r1: ok" in capsys.readouterr().out
    fake(repo.root, "truncated")
    assert cli.main([*args, str(tmp_path / "b")]) == 2
    assert capsys.readouterr().err.startswith("hk: error: ")
    assert cli.main([*args, str(tmp_path / "c"), "--pilot"]) == 1
    assert "main r1: failed" in capsys.readouterr().out


def test_an_artefact_changed_by_prepare_is_not_run(plain, tmp_path):
    root = plain()
    edit(root, "timeout_s = 30", 'timeout_s = 30\nprepare = ["python3", "tools/copy.py", "tools/model.new", "{artefact}"]')
    copy = "import shutil, sys\nshutil.copy(sys.argv[1], sys.argv[2])\n"
    (root / "tools/copy.py").write_text(copy, encoding="utf-8")
    (root / "tools/model.new").write_text("S1\tZ\n", encoding="utf-8")
    edit(root, 'inclusion_rule = "Runs offline."', 'inclusion_rule = "Runs offline."\nprotocol_files = ["tools/model.new", "tools/copy.py"]')
    with pytest.raises(runner.RunError, match="changed since the run began"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_changed_input_data_executes_nothing(plain, tmp_path):
    root = plain()
    (root / "data/input.txt").write_text("S1\n", encoding="utf-8")
    with pytest.raises(runner.RunError, match="input cohort-in: input.txt: changed"):
        go(root, tmp_path)
    assert not ran(tmp_path) and not (tmp_path / "results").exists()


def commit_lock_push(repo):
    repo.commit("project")
    lock.add(repo.root, "speed")
    repo.commit("lock")
    repo.push()


@pytest.fixture
def fresh(plain, tmp_path, monkeypatch):
    """A repository to change before it is locked."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return Repo(plain(), tmp_path / "remote.git")


def test_a_scored_run_of_a_script_inside_a_directory_artefact(fresh, tmp_path):
    root = fresh.root
    (root / "tools/pkg").mkdir()
    shutil.move(root / "tools/classifier.py", root / "tools/pkg/classifier.py")
    digest = hashing.sha256_file(root / "tools/pkg/classifier.py")
    (root / "tools/pkg.sha256").write_text(f"{digest}  classifier.py\n", "utf-8")
    old = (root / BENCH).read_text("utf-8")
    start = old.index('artefact = { path = "tools/model.txt"')
    line = old[start:].splitlines()[0]
    edit(root, line, 'artefact = { path = "tools/pkg", manifest = "tools/pkg.sha256" }')
    edit(root, 'wrapper = "tools/classifier.py"\n', "")
    edit(root, '"tools/classifier.py", "{artefact}"', '"tools/pkg/classifier.py", "tools/model.txt"')
    edit(root, 'inclusion_rule = "Runs offline."', 'inclusion_rule = "Runs offline."\nprotocol_files = ["tools/model.txt"]')
    commit_lock_push(fresh)
    assert go(root, tmp_path, pilot=False).failed == 0


def test_a_scored_run_may_name_the_artefact_file_in_run(fresh, tmp_path):
    edit(fresh.root, '"{artefact}", "{input}"', '"tools/model.txt", "{input}"')
    commit_lock_push(fresh)
    assert go(fresh.root, tmp_path, pilot=False).failed == 0


def test_a_scored_run_records_each_version_output(fresh, tmp_path):
    show = "import sys\nprint(open(sys.argv[1], encoding='utf-8').read())\n"
    (fresh.root / "tools/show.py").write_text(show, encoding="utf-8")
    command = 'version_cmd = ["python3", "tools/show.py", "{artefact}"]'
    edit(fresh.root, 'version = "1.0"', command)
    listed = 'inclusion_rule = "Runs offline."'
    edit(fresh.root, listed, listed + '\nprotocol_files = ["tools/show.py"]')
    commit_lock_push(fresh)
    record = go(fresh.root, tmp_path, pilot=False).records[0]
    assert record["tool_version"].startswith("S1\tCALL-A")


@pytest.mark.parametrize(
    "broken, why",
    [
        ("run-attached-option", "scripts/x.py, which is not hashed"),
        ("run-python-inline", "after launcher python3"),
    ],
)
def test_broken_commands_that_cannot_be_trusted_run_nothing(tmp_path, monkeypatch, broken, why):
    monkeypatch.setenv("HK_MARKER", str(tmp_path / "marker"))
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    use(root, broken)
    assert any(why in problem for problem in declare.check(root))
    with pytest.raises(runner.RunError, match="bench check"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_broken_symlink_leading_outside_runs_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("HK_MARKER", str(tmp_path / "marker"))
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    use(root, "run-symlink-outside")
    shutil.copy(TESTS / "tools" / "good.py", tmp_path / "evil.py")
    (root / "tools/outside.py").symlink_to(tmp_path / "evil.py")
    assert any("outside the repository" in p for p in declare.check(root))
    with pytest.raises(runner.RunError, match="bench check"):
        go(root, tmp_path)
    assert not ran(tmp_path)


def test_a_protocol_changed_during_a_scored_run_stops_it(fresh, tmp_path, monkeypatch):
    fake(fresh.root, "edits_the_log")
    commit_lock_push(fresh)
    monkeypatch.setenv("HK_EDIT", str(fresh.root / "METHOD_LOG.md"))
    with pytest.raises(runner.RunError, match="does not verify.*METHOD_LOG"):
        go(fresh.root, tmp_path, pilot=False)
    assert len(list((tmp_path / "results").rglob("record.json"))) == 1


def test_ignored_files_are_excepted_and_listed(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text("out/\n", encoding="utf-8")
    commit_lock_push(fresh)
    go(fresh.root, tmp_path, pilot=False, name="project/out/first")
    summary = go(fresh.root, tmp_path, pilot=False, name="project/out/second")
    assert summary.ignored == ("out/",)
    stored = json.loads((summary.results / "run.json").read_text("utf-8"))
    assert stored["ignored_and_excepted"] == ["out/"]


def test_scored_results_inside_the_repository_must_be_ignored(scored, tmp_path):
    repo = scored()
    with pytest.raises(runner.RunError, match="ignored by git"):
        go(repo.root, tmp_path, pilot=False, name="project/results")
    assert not ran(tmp_path)


def test_a_project_below_the_top_sees_changes_above_it(plain, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = plain()
    monkeypatch.delenv("HK_MARKER")  # it would be a stray file in this repository
    repo = Repo(tmp_path, tmp_path.parent / f"{tmp_path.name}-remote.git")
    repo.commit("project in a folder")
    lock.add(root, "speed")
    repo.commit("lock")
    repo.push()
    assert go(root, tmp_path.parent / f"{tmp_path.name}-a", pilot=False).failed == 0
    (tmp_path / "stray.txt").write_text("", encoding="utf-8")
    with pytest.raises(runner.RunError, match="not clean.*stray.txt"):
        go(root, tmp_path.parent / f"{tmp_path.name}-b", pilot=False)


@pytest.mark.parametrize("broken", ["tool-caches-in-cwd", "tool-caches-in-cwd-swapped"])
def test_broken_a_cache_in_cwd_reaches_no_other_run(scored, tmp_path, broken):
    """In either order each configuration publishes its own mode's calls."""
    repo = scored(broken)
    summary = go(repo.root, tmp_path, pilot=False)
    model = (repo.root / "tools/model.txt").read_text(encoding="utf-8").split()
    for record in summary.records:
        name = f"{record['order']:03d}-{record['config']}-r{record['repetition']}"
        text = (tmp_path / "results/runs" / name / "calls.tsv").read_text("utf-8")
        first_call = text.splitlines()[1].split("\t")[2]
        assert first_call == model[3 if record["config"] == "second" else 1]


@pytest.mark.parametrize(
    ("broken", "name"),
    [("tool-writes-into-work", "cache"), ("tool-rewrites-work", "index")],
)
def test_broken_a_run_may_not_write_into_work(plain, tmp_path, broken, name):
    root = plain(broken)
    with pytest.raises(runner.RunError, match=f"{{work}}.*{name}.*in prepare"):
        go(root, tmp_path)
    assert not list(tmp_path.glob("results/runs/*/record.json"))
    assert not list(tmp_path.glob("results/runs/*/calls.tsv"))
