"""Code a project declares to be no part of its subject (issue 11): left out of
the subject hash, named in the lock, and still refused to scoring."""

import json

import pytest
from test_code_hashes import locked_record, verify, write
from test_runner import commit_lock_push, edit, fresh, go, plain, use  # noqa: F401

from harnesskit import cli, declare, export, lock, protocol, score

REMOTE = 'remote = "origin"'
KEY = '\nnot_subject_code = ["tests", "docs/conf.py"]'


def with_tests(repo, key=KEY):
    write(repo.root, "tests/test_thing.py", "X = 1\n")
    write(repo.root, "tests/deep/test_more.py", "X = 1\n")
    write(repo.root, "docs/conf.py", "X = 1\n")
    write(repo.root, "helper.py", "X = 1\n")
    if key:
        edit(repo.root, REMOTE, REMOTE + key)
    commit_lock_push(repo)
    return repo


def test_broken_without_the_key_a_new_test_makes_the_lock_differ(fresh):
    repo = with_tests(fresh, key="")
    write(repo.root, "tests/test_new.py", "X = 1\n")
    repo.commit("a test")
    assert verify(repo.root).changes == ("subject: tests/test_new.py",)


def test_listed_code_is_left_out_of_the_subject_hash_and_named_in_the_lock(fresh):
    repo = with_tests(fresh)
    record = locked_record(repo.root)
    code = set(record["subject"]["repository_code"])
    assert "helper.py" in code
    assert not {"tests/test_thing.py", "tests/deep/test_more.py", "docs/conf.py"} & code
    assert record["not_subject_code"] == {
        "paths": ["tests", "docs/conf.py"],
        "files": ["docs/conf.py", "tests/deep/test_more.py", "tests/test_thing.py"],
    }


def test_adding_and_changing_listed_code_leaves_the_lock_standing(fresh, tmp_path):
    repo = with_tests(fresh)
    write(repo.root, "tests/test_new.py", "X = 1\n")
    write(repo.root, "tests/test_thing.py", "X = 2\n")
    write(repo.root, "docs/conf.py", "X = 2\n")
    repo.commit("tests and docs")
    repo.push()
    assert verify(repo.root).changes == ()
    summary = go(repo.root, tmp_path, pilot=False)
    assert (summary.failed, len(summary.records)) == (0, 2)


def test_code_that_is_not_listed_still_makes_the_lock_differ(fresh):
    repo = with_tests(fresh)
    write(repo.root, "helper.py", "X = 2\n")
    write(repo.root, "tests_extra/test_other.py", "X = 1\n")  # not below "tests"
    repo.commit("a change")
    assert verify(repo.root).changes == (
        "subject: helper.py",
        "subject: tests_extra/test_other.py",
    )


def test_a_project_without_the_key_gets_the_lock_it_always_got(fresh):
    """The subject record has no new field, so its hash is the one 0.1 gives."""
    repo = with_tests(fresh, key="")
    record = locked_record(repo.root)
    assert "not_subject_code" not in record
    assert set(record["subject"]) == {
        "hash", "id", "version", "version_cmd", "artefact_sha256", "repository_code"
    }
    assert set(vars(protocol.SubjectState("", "", (), "", {}))) == set(
        record["subject"]
    ) - {"hash"}


def test_broken_scoring_may_not_import_code_that_is_left_out(fresh):
    repo = fresh
    write(repo.root, "tests/__init__.py", "")
    write(repo.root, "tests/shared.py", "SCALE = 1\n")
    parser = repo.root / "project_bench.py"
    parser.write_text(
        "from tests import shared  # noqa: F401\n" + parser.read_text("utf-8"),
        encoding="utf-8",
    )
    edit(repo.root, REMOTE, REMOTE + KEY.replace(', "docs/conf.py"', ""))
    repo.commit("project")
    with pytest.raises(lock.LockError, match="tests/(__init__|shared).py"):
        lock.add(repo.root, "speed")


def test_code_the_protocol_holds_stays_held_though_listed(fresh):
    repo = fresh
    write(repo.root, "harness/rules.py", "X = 1\n")
    edit(repo.root, REMOTE, REMOTE + '\nnot_subject_code = ["harness", "tools"]')
    commit_lock_push(repo)
    record = locked_record(repo.root)
    assert "harness/rules.py" in record["protocol"]["files"]
    assert "tools/classifier.py" in record["protocol"]["files"]  # the wrapper
    assert record["not_subject_code"]["files"] == []
    write(repo.root, "harness/rules.py", "X = 2\n")
    repo.commit("rules")
    assert verify(repo.root).changes == ("protocol: harness/rules.py",)


def test_broken_a_listed_path_must_be_inside_the_project(plain):
    root = plain()
    use(root, "not-subject-code-outside")
    assert declare.check(root) == [
        "bench.toml: project: 'not_subject_code' must list paths inside the project",
    ]
    edit(root, '["../elsewhere", "/abs", "nowhere"]', '["nowhere"]')
    assert declare.check(root) == []  # what it matches is the lock's to say


@pytest.mark.parametrize("path", ["nowhere", "Tests", "docs"])
def test_broken_a_listed_path_that_matches_no_tracked_code_is_refused_at_the_lock(
    fresh, path
):
    """Misspelt, in the wrong case, or with no code below it: the key would do
    nothing, and nothing would say so."""
    repo = fresh
    write(repo.root, "tests/test_thing.py", "X = 1\n")
    write(repo.root, "docs/notes.txt", "a note\n")
    edit(repo.root, REMOTE, REMOTE + f'\nnot_subject_code = ["tests", "{path}"]')
    repo.commit("project")
    said = f"not_subject_code: {path} matches no tracked code file"
    with pytest.raises(lock.LockError, match=said):
        lock.add(repo.root, "speed")


def test_deleting_a_listed_path_after_the_run_leaves_the_results_standing(benched):
    def prepare(root):
        write(root, "tests/test_thing.py", "X = 1\n")
        write(root, "docs/conf.py", "X = 1\n")
        edit(root, REMOTE, REMOTE + '\nnot_subject_code = ["docs/conf.py", "tests"]')

    repo, results = benched(prepare=prepare)
    repo.git("rm", "-q", "docs/conf.py")
    repo.commit("no docs")
    assert verify(repo.root, "accuracy").changes == ()
    document = export.export(repo.root, "accuracy", results)
    assert document["changed_since_lock"] == ["docs/conf.py"]
    following = lock.add(repo.root, "accuracy", subject_only=True)
    assert following.name == "accuracy.2.json"


def test_a_declared_artefact_below_a_listed_directory_is_not_named_as_left_out(
    benched,
):
    """Its digest is in the protocol hash, so the lock may not call it unheld."""

    def prepare(root):
        write(root, "tools/notes.py", "X = 1\n")
        edit(root, REMOTE, REMOTE + '\nnot_subject_code = ["tools"]')

    repo, _ = benched(prepare=prepare)
    record = locked_record(repo.root)
    assert "converter caller" in record["protocol"]["competitor_artefacts"]
    assert record["not_subject_code"]["files"] == ["tools/notes.py"]


LAZY = (
    "def tree(path: Path):\n"
    "    from scripts.rules import A  # noqa: F401\n"
)


def test_broken_score_refuses_a_mapping_that_imports_left_out_code_when_called(
    benched,
):
    """`lock add` loads the mapping and cannot see an import inside a function."""

    def prepare(root):
        write(root, "scripts/rules.py", "A = 1\n")
        mapping = root / "mapping.py"
        text = mapping.read_text("utf-8")
        assert "def tree(path: Path):\n" in text
        mapping.write_text(text.replace("def tree(path: Path):\n", LAZY), "utf-8")
        edit(root, REMOTE, REMOTE + '\nnot_subject_code = ["scripts"]')

    repo, results = benched(prepare=prepare)
    with pytest.raises(Exception, match="scripts/rules.py.*neither hash"):
        score.score(repo.root, "accuracy", results)


def test_strict_tree_does_not_refuse_a_change_to_listed_code(benched):
    def prepare(root):
        write(root, "tests/test_thing.py", "X = 1\n")
        edit(root, REMOTE, REMOTE + '\nstrict_tree = true\nnot_subject_code = ["tests"]')

    repo, results = benched(prepare=prepare)
    write(repo.root, "tests/test_thing.py", "X = 2\n")
    write(repo.root, "notes.txt", "a note\n")
    repo.commit("after the run")
    with pytest.raises(export.ExportError, match="strict_tree.*notes.txt"):
        export.export(repo.root, "accuracy", results)
    repo.git("rm", "-q", "notes.txt")
    repo.commit("no note")
    document = export.export(repo.root, "accuracy", results)
    assert document["changed_since_lock"] == ["tests/test_thing.py"]
    assert document["not_subject_code"] == ["tests"]
    json.dumps(document)


def test_lock_add_says_how_much_is_left_out(fresh, capsys):
    repo = fresh
    write(repo.root, "tests/test_thing.py", "X = 1\n")
    edit(repo.root, REMOTE, REMOTE + '\nnot_subject_code = ["tests"]')
    repo.commit("project")
    assert cli.main(["lock", "add", "speed", "--root", str(repo.root)]) == 0
    said = "in neither hash, by not_subject_code: 1 tracked code file(s), named in the lock"
    assert said in capsys.readouterr().out.splitlines()


def test_broken_strict_tree_still_refuses_a_data_file_below_a_listed_directory(
    benched,
):
    """Only code is left out: a table a parser could read is no part of that."""

    def prepare(root):
        write(root, "tests/test_thing.py", "X = 1\n")
        write(root, "tests/expected.tsv", "S1\tH1\n")
        edit(root, REMOTE, REMOTE + '\nstrict_tree = true\nnot_subject_code = ["tests"]')

    repo, results = benched(prepare=prepare)
    write(repo.root, "tests/expected.tsv", "S1\tH2\n")
    repo.commit("after the run")
    with pytest.raises(export.ExportError, match="strict_tree.*tests/expected.tsv"):
        export.export(repo.root, "accuracy", results)
