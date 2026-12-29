"""A file is left out of `changed_since_lock` only when the lock's digest holds it."""

import pytest

from harnesskit import declare, export, lock, sincelock

RESOURCE = "tools/graph.bin"
NOTES = "harness/locks/notes.py"


def listed(repo, name="accuracy"):
    held, record, commit = lock.current(repo.root, name)
    return sincelock.names(repo.root, record, commit, declare.load(repo.root).bench)


def append(repo, rel, text):
    with open(repo.root / rel, "a", encoding="utf-8") as handle:
        handle.write(text)


@pytest.mark.parametrize("rel", [RESOURCE, "tools/other.txt"])
def test_broken_a_declared_file_edited_after_the_lock_is_refused_and_listed(
    benched, rel
):
    repo, results = benched("declared-resource")
    assert listed(repo) == []
    append(repo, rel, "edited\n")
    assert listed(repo) == [rel]
    with pytest.raises(export.ExportError, match=f"{rel}: changed"):
        export.export(repo.root, "accuracy", results)


def test_broken_a_deleted_declared_file_is_listed(benched):
    repo, _ = benched("declared-resource")
    (repo.root / RESOURCE).unlink()
    assert listed(repo) == [RESOURCE]


def test_an_edit_that_was_undone_is_covered(benched):
    repo, _ = benched("declared-resource")
    original = (repo.root / RESOURCE).read_bytes()
    (repo.root / RESOURCE).write_bytes(b"graph 2\n")
    repo.commit("edit")
    (repo.root / RESOURCE).write_bytes(original)
    assert listed(repo) == []


def second_lock(repo):
    entry = (repo.root / "METHOD_LOG.md").read_text(encoding="utf-8")
    second = entry.split("## 1.")[1]
    append(repo, "METHOD_LOG.md", "\n## 2." + second)
    repo.commit("entry")
    lock.add(repo.root, "accuracy.2")
    repo.commit("second lock")


def test_a_lock_added_since_is_exempt(benched):
    repo, _ = benched()
    held, record, commit = lock.current(repo.root, "accuracy")
    second_lock(repo)
    bench = declare.load(repo.root).bench
    assert sincelock.names(repo.root, record, commit, bench) == []


def test_broken_other_files_among_the_locks_are_listed(benched):
    repo, _ = benched()
    second_lock(repo)
    append(repo, "harness/locks/accuracy.json", "\n")
    (repo.root / NOTES).write_text("X = 1\n", encoding="utf-8")
    (repo.root / "harness/locks/other.json").write_text("{}\n", encoding="utf-8")
    (repo.root / "harness/locks/old").mkdir()
    (repo.root / "harness/locks/old/accuracy.json").write_text("{}\n", "utf-8")
    repo.commit("strays among the locks")
    assert listed(repo) == [
        "harness/locks/accuracy.json",
        NOTES,
        "harness/locks/old/accuracy.json",
        "harness/locks/other.json",
    ]


def test_broken_a_deleted_lock_is_listed(benched):
    repo, _ = benched()
    second_lock(repo)
    (repo.root / "harness/locks/accuracy.json").unlink()
    assert listed(repo) == ["harness/locks/accuracy.json"]
