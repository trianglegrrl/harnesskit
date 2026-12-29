"""Clearing licence terms leaves finished results valid; pending stops an export."""

import json

import pytest

from harnesskit import declare, export, lock, score, sincelock

BENCH = "harness/bench.toml"
PENDING = 'terms_state = "approval-pending"\n'
# the thing, and the line of its table after which a state can be written
THINGS = {
    "tree": ("alt", 'id = "alt"\n'),
    "tool": ("other", 'id = "other"\nstatus = "run"\n'),
    "converter": ("caller", 'id = "caller"\n'),
}


def edit(repo, old, new):
    path = repo.root / BENCH
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def pending(kind):
    def prepare(root):
        line = THINGS[kind][1]
        path = root / BENCH
        text = path.read_text(encoding="utf-8")
        assert text.count(line) == 1
        path.write_text(text.replace(line, line + PENDING), encoding="utf-8")

    return prepare


def locked_hash(repo):
    return lock.current(repo.root, "accuracy")[1]["protocol"]["hash"]


def listed(repo):
    _, record, commit = lock.current(repo.root, "accuracy")
    return sincelock.names(repo.root, record, commit, declare.load(repo.root).bench)


@pytest.mark.parametrize("kind", THINGS)
def test_cleared_after_scoring_exports_under_the_same_lock(benched, kind):
    repo, results = benched(prepare=pending(kind))
    score.scored(repo.root, score.checked(repo.root, "accuracy", results))
    name = THINGS[kind][0]
    with pytest.raises(export.ExportError, match=f"{kind} {name}, whose terms"):
        export.export(repo.root, "accuracy", results)
    before = locked_hash(repo)
    edit(repo, PENDING, 'terms_state = "cleared"\n')
    assert lock.verify(repo.root, "accuracy").changes == ()
    assert listed(repo) == []
    document = export.export(repo.root, "accuracy", results)
    assert document["protocol_hash"] == before
    assert document["terms_state"][kind][name] == "cleared"
    assert document["changed_since_lock"] == []


def test_the_states_read_are_recorded_for_each_thing(benched, tmp_path):
    repo, results = benched()
    document = export.export(repo.root, "accuracy", results)
    assert document["terms_state"] == {
        "tool": {"subject": "cleared", "other": "cleared"},
        "tree": {"pt": "cleared", "alt": "cleared"},
        "converter": {"caller": "cleared"},
    }
    export.write(document, tmp_path / "out")
    written = json.loads((tmp_path / "out/export.json").read_text(encoding="utf-8"))
    assert written["terms_state"] == document["terms_state"]


def test_broken_another_terms_field_changed_with_the_state(benched):
    repo, results = benched("export-approval-pending")
    edit(repo, PENDING, 'terms_state = "cleared"\n')
    edit(repo, 'terms = "public"', 'terms = "CC-BY-4.0"')
    assert lock.verify(repo.root, "accuracy").protocol_changes == (BENCH,)
    assert listed(repo) == [BENCH]
    with pytest.raises(export.ExportError, match="bench.toml"):
        export.export(repo.root, "accuracy", results)


@pytest.mark.parametrize("kind", THINGS)
def test_broken_cleared_back_to_pending_refuses_the_export(benched, kind):
    repo, results = benched()
    export.export(repo.root, "accuracy", results)
    name, line = THINGS[kind]
    edit(repo, line, line + PENDING)
    assert lock.verify(repo.root, "accuracy").changes == ()
    with pytest.raises(export.ExportError, match=f"{kind} {name}, whose terms"):
        export.export(repo.root, "accuracy", results)


def test_a_state_and_a_comment_still_verify(benched):
    repo, _ = benched("export-approval-pending")
    edit(repo, PENDING, '# cleared by letter\n\nterms_state   =   "cleared"\n')
    assert lock.verify(repo.root, "accuracy").changes == ()
    assert listed(repo) == []


def test_broken_any_other_edit_beside_the_state_is_caught(benched):
    repo, _ = benched("export-approval-pending")
    edit(repo, PENDING, "")
    edit(repo, "max_no_call = 0.2", "max_no_call = 0.9")
    assert lock.verify(repo.root, "accuracy").protocol_changes == (BENCH,)
