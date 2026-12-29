import json
import os

import pytest

from conftest import Repo
from harnesskit import lock

NAME = "speed-accuracy"
LOCK = f"harness/locks/{NAME}.json"


@pytest.fixture
def locked(repo):
    """A repository whose lock is added, committed and pushed."""
    lock.add(repo.root, NAME)
    repo.commit("lock")
    repo.push()
    return repo


SHOW = "import sys\nprint(open(sys.argv[1], encoding='utf-8').read().strip())\n"


def edit(repo, rel, old, new):
    path = repo.root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_add_writes_both_hashes(repo):
    path = lock.add(repo.root, NAME)
    record = json.loads(path.read_text(encoding="utf-8"))
    assert path == repo.root / LOCK
    assert len(record["protocol"]["hash"]) == len(record["subject"]["hash"]) == 64
    assert set(record["protocol"]["files"]) == {
        "harness/bench.toml",
        "harness/truth.toml",
        "project_bench.py",
        "scorer.py",
        "truth_labels.tsv",
        "data/cohort.sha256",
        "data/cohort.samples",
        "data/cohort.vcf.sha256",
        "data/cohort.pairs.tsv",
        "data/cohort.labels.tsv",
        "data/cohort.files.tsv",
        "data/cohort-thin.sha256",
        "data/cohort-thin.samples",
        "trees/differences.tsv",
        "wrappers/betacall.sh",
    }
    assert set(record["protocol"]["competitor_artefacts"]) == {"betacall"}
    assert record["protocol"]["tree_artefacts"] == {
        "reftree-2": "a" * 64,
        "reftree-2-betacall": "c" * 64,
    }
    assert record["log_entries"] == [1]


def test_ok_lock_verifies_and_is_pushed(locked):
    result = lock.verify(locked.root, NAME, rehash=True)
    assert (result.summary, result.changes, result.pushed) == ("ok", (), True)


def test_broken_protocol_change_is_named(locked):
    locked.overlay("lock-protocol-changed")
    result = lock.verify(locked.root, NAME)
    assert result.summary == "protocol only"
    assert result.changes == ("protocol: scorer.py",)


def test_broken_subject_change_is_subject_only(locked):
    locked.overlay("lock-subject-changed")
    result = lock.verify(locked.root, NAME)
    assert result.summary == "subject only"
    assert result.changes == ("subject: artefact_sha256",)


def test_both_change(locked):
    locked.overlay("lock-subject-changed")
    locked.overlay("lock-protocol-changed")
    assert lock.verify(locked.root, NAME).summary == "protocol and subject"


def test_broken_data_change_is_seen_only_with_rehash(locked):
    locked.overlay("lock-data-changed")
    assert lock.verify(locked.root, NAME).summary == "ok"
    result = lock.verify(locked.root, NAME, rehash=True)
    assert result.summary == "protocol only"
    assert "protocol: data/cohort.sha256: cohort.vcf: changed" in result.changes


def test_tree_hash_and_log_entry_changes_are_named(locked):
    edit(locked, "harness/bench.toml", "a" * 64, "c" * 64)
    edit(locked, "METHOD_LOG.md", "Run every", "Run some")
    changes = lock.verify(locked.root, NAME).changes
    assert "protocol: tree artefact reftree-2" in changes
    assert f"protocol: METHOD_LOG.md entries for {NAME}" in changes


def test_deleted_protocol_files_are_named_not_raised(locked):
    (locked.root / "scorer.py").unlink()
    (locked.root / "project_bench.py").unlink()
    changes = lock.verify(locked.root, NAME).changes
    assert "protocol: scorer.py" in changes
    assert "protocol: project_bench.py" in changes


def test_an_edited_lock_does_not_verify_or_count_as_pushed(locked):
    path = locked.root / LOCK
    record = json.loads(path.read_text(encoding="utf-8"))
    record["protocol"]["hash"] = "0" * 64
    path.write_text(json.dumps(record), encoding="utf-8")
    assert lock.verify(locked.root, NAME).summary == "protocol only"
    assert lock.pushed(locked.root, NAME) is False


@pytest.mark.parametrize("text", ["{", "[]", '{"protocol": 1}'])
def test_an_unreadable_lock_is_an_error(locked, text):
    (locked.root / LOCK).write_text(text, encoding="utf-8")
    with pytest.raises(lock.LockError, match="not a lock file"):
        lock.verify(locked.root, NAME)


@pytest.mark.parametrize(
    "rel", ["scorer.py", "harness/truth.toml", "data/cohort.samples"]
)
def test_add_refuses_uncommitted_protocol_files(repo, rel):
    path = repo.root / rel
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(lock.LockError, match=f"uncommitted changes: {rel}"):
        lock.add(repo.root, NAME)
    assert not (repo.root / LOCK).exists()


def test_add_refuses_an_ignored_untracked_protocol_file(repo):
    repo.git("rm", "-q", "--cached", "scorer.py")
    (repo.root / ".gitignore").write_text("scorer.py\n", encoding="utf-8")
    repo.commit("untrack the scorer")
    with pytest.raises(lock.LockError, match="not tracked by git: scorer.py"):
        lock.add(repo.root, NAME)


def test_add_refuses_a_subject_artefact_that_differs(repo):
    (repo.root / "tools/subject.bin").write_text("other\n", encoding="utf-8")
    with pytest.raises(lock.LockError, match="tools/subject.bin.*differs"):
        lock.add(repo.root, NAME)


@pytest.mark.parametrize(
    "broken, message",
    [
        ("two-primary-configs", "hk bench check"),
        ("log-numbering-gap", "hk log check"),
    ],
)
def test_add_refuses_a_project_that_fails_its_checks(repo, broken, message):
    repo.overlay(broken)
    repo.commit("broken")
    with pytest.raises(lock.LockError, match=message):
        lock.add(repo.root, NAME)


def test_add_refuses_an_unknown_analysis_and_one_with_no_entry(repo):
    with pytest.raises(lock.LockError, match="'memory' is not declared"):
        lock.add(repo.root, "memory")
    with pytest.raises(lock.LockError, match="not a lock name"):
        lock.add(repo.root, "../x")
    second = '[analysis.m]\ninclusion_rule = "r"\n\n[analysis.speed-accuracy]'
    edit(repo, "harness/bench.toml", "[analysis.speed-accuracy]", second)
    repo.commit("second analysis")
    with pytest.raises(lock.LockError, match="no METHOD_LOG.md entry for m"):
        lock.add(repo.root, "m")


def test_add_never_overwrites_and_numbers_the_successor(locked):
    with pytest.raises(lock.LockError, match=f"hk lock add {NAME}.2"):
        lock.add(locked.root, NAME)
    with pytest.raises(lock.LockError, match="new METHOD_LOG.md entry"):
        lock.add(locked.root, f"{NAME}.2")
    with pytest.raises(lock.LockError, match=f"hk lock add {NAME}.2"):
        lock.add(locked.root, f"{NAME}.3")
    locked.overlay("lock-not-pushed")
    locked.commit("log entry 2")
    assert lock.add(locked.root, f"{NAME}.2").name == f"{NAME}.2.json"
    assert lock.verify(locked.root, NAME).name == f"{NAME}.2"
    assert lock.verify(locked.root, f"{NAME}.1").summary == "protocol only"


def test_broken_unpushed_lock_is_not_pushed(locked):
    locked.overlay("lock-not-pushed")
    locked.commit("log entry 2")
    lock.add(locked.root, f"{NAME}.2")
    assert lock.pushed(locked.root, f"{NAME}.2") is False
    locked.commit("lock 2")
    assert lock.pushed(locked.root, f"{NAME}.2") is False
    assert lock.pushed(locked.root, NAME) is False  # the latest lock is .2
    assert lock.pushed(locked.root, f"{NAME}.1") is True
    locked.push()
    assert lock.pushed(locked.root, NAME) is True


def test_no_lock(repo):
    assert lock.pushed(repo.root, NAME) is False
    with pytest.raises(lock.LockError, match="no lock"):
        lock.verify(repo.root, NAME)


def test_version_cmd_output_is_the_subject_version(repo):
    (repo.root / "show.py").write_text(SHOW, encoding="utf-8")
    command = 'version_cmd = ["python3", "show.py", "{artefact}"]'
    edit(repo, "harness/bench.toml", 'version = "1.0"', command)
    listed = 'protocol_files = ["scorer.py", "truth_labels.tsv"'
    edit(repo, "harness/bench.toml", listed, listed + ', "show.py"')
    repo.commit("version command")
    record = json.loads(lock.add(repo.root, NAME).read_text(encoding="utf-8"))
    assert record["subject"]["version"] == "subject build one"


def test_a_failing_version_cmd_is_an_error(repo):
    edit(repo, "harness/bench.toml", 'version = "1.0"', 'version_cmd = ["no-such-program"]')
    repo.commit("version command")
    with pytest.raises(lock.LockError, match="version_cmd"):
        lock.add(repo.root, NAME)


def test_outside_a_git_repository(project):
    with pytest.raises(lock.LockError, match="not a git repository"):
        lock.add(project(), NAME)


def test_a_project_in_a_subdirectory_of_its_repository(project, tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = project()
    repo = Repo(tmp_path, tmp_path.parent / f"{tmp_path.name}-remote.git")
    repo.commit("project in a folder")
    lock.add(root, NAME)
    repo.commit("lock")
    repo.push()
    result = lock.verify(root, NAME)
    assert (result.summary, result.pushed) == ("ok", True)


def test_a_tool_entry_that_is_not_a_table_is_reported_not_raised(locked):
    (locked.root / "harness/bench.toml").write_text(
        'tool = [1]\n[subject]\nid = "x"\n', encoding="utf-8"
    )
    assert lock.verify(locked.root, NAME).summary == "protocol and subject"


@pytest.mark.parametrize(
    "rel",
    [
        "wrappers/betacall.sh",
        "data/cohort.pairs.tsv",
        "data/cohort.files.tsv",
        "trees/differences.tsv",
    ],
)
def test_every_declared_file_is_in_the_protocol(locked, rel):
    path = locked.root / rel
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert lock.verify(locked.root, NAME).changes == (f"protocol: {rel}",)


def test_a_new_subject_version_is_subject_only(locked):
    edit(locked, "harness/bench.toml", 'version = "1.0"', 'version = "1.1"')
    assert lock.verify(locked.root, NAME).changes == ("subject: version",)


def test_another_field_of_the_subject_tool_is_protocol(locked):
    edit(locked, "harness/bench.toml", "timeout_s = 3600\nparser = \"project_bench:parse_alphacall\"", "timeout_s = 60\nparser = \"project_bench:parse_alphacall\"")
    assert lock.verify(locked.root, NAME).changes == ("protocol: harness/bench.toml",)


def record_of(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_subject_successor_keeps_the_protocol_and_needs_no_entry(locked):
    locked.overlay("lock-subject-changed")
    locked.commit("fix the subject")
    with pytest.raises(lock.LockError, match="--subject"):
        lock.add(locked.root, f"{NAME}.2")
    path = lock.add(locked.root, NAME, subject_only=True)
    first, second = record_of(locked.root / LOCK), record_of(path)
    assert path.name == f"{NAME}.2.json"
    assert second["protocol"] == first["protocol"]
    assert second["subject"]["hash"] != first["subject"]["hash"]
    assert second["log_entries"] == [1]
    assert lock.verify(locked.root, NAME).summary == "ok"


def test_broken_subject_successor_after_a_protocol_change(locked):
    locked.overlay("lock-subject-flag-protocol-changed")
    locked.commit("fix the subject and change the scorer")
    with pytest.raises(lock.LockError, match="protocol differs.*scorer.py"):
        lock.add(locked.root, NAME, subject_only=True)
    assert not (locked.root / f"harness/locks/{NAME}.2.json").exists()


def test_subject_successor_refuses_a_new_log_entry_too(locked):
    locked.overlay("lock-not-pushed")
    locked.commit("log entry 2")
    with pytest.raises(lock.LockError, match="METHOD_LOG.md entries"):
        lock.add(locked.root, NAME, subject_only=True)


def test_subject_successor_needs_a_first_lock_and_the_next_number(repo):
    with pytest.raises(lock.LockError, match="no lock"):
        lock.add(repo.root, NAME, subject_only=True)
    lock.add(repo.root, NAME)
    repo.commit("lock")
    with pytest.raises(lock.LockError, match=f"next number is {NAME}.2"):
        lock.add(repo.root, f"{NAME}.3", subject_only=True)
    assert lock.add(repo.root, f"{NAME}.2", subject_only=True).is_file()


def test_broken_lock_pushed_to_another_remote_is_not_pushed(locked, tmp_path):
    locked.git("init", "-q", "--bare", str(tmp_path / "side.git"))
    locked.git("remote", "add", "side", str(tmp_path / "side.git"))
    locked.overlay("lock-pushed-elsewhere")
    locked.commit("log entry 2")
    lock.add(locked.root, f"{NAME}.2")
    locked.commit("lock 2")
    locked.git("push", "-q", "side", "main")
    assert lock.pushed(locked.root, f"{NAME}.2") is False
    locked.push()
    assert lock.pushed(locked.root, f"{NAME}.2") is True


def test_add_needs_a_declared_remote(repo):
    edit(repo, "harness/bench.toml", '[project]\nremote = "origin"\n', "")
    repo.commit("no remote")
    with pytest.raises(lock.LockError, match="remote"):
        lock.add(repo.root, NAME)


def test_the_declared_remote_is_in_the_protocol(locked):
    edit(locked, "harness/bench.toml", 'remote = "origin"', 'remote = "side"')
    assert lock.verify(locked.root, NAME).changes == ("protocol: harness/bench.toml",)
