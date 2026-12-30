"""An `Explains` entry says why a run was flagged. No lock holds it, and it
decides nothing."""

import json
import re

import pytest
from conftest import TESTS

from harnesskit import declare, export, lock, methodlog, runner, score, truthsets
from harnesskit.measure import PortableMeasurer

LOG = "METHOD_LOG.md"
BOTH = "results/003-other-r1, results/006-other-r2"


def entry(number, explains=None, truth="none", mark="none", analysis="accuracy"):
    text = (
        f"## {number}. Why runs were flagged (2026-12-21)\n"
        f"**Analysis:** {analysis}\n**Plan:** as entry 1\n**Now:** Nothing changes.\n"
        "**Reason:** The tool declines.\n**Known before the change:** the flags\n"
        f"**Truth:** {truth}\n**Pass mark:** {mark}\n**After a result:** yes\n"
    )
    return text if explains is None else f"{text}**Explains:** {explains}\n"


def append(root, text):
    path = root / LOG
    path.write_text(f"{path.read_text('utf-8')}\n{text}", encoding="utf-8")


def stored(root):
    return lock.current(root, "accuracy")[1]


def test_a_run_explained_after_the_lock_leaves_the_lock_usable(benched, tmp_path):
    repo, results = benched("export-flagged")
    with pytest.raises(export.ExportError, match=r"\*\*Explains:\*\* results/003"):
        export.export(repo.root, "accuracy", results)
    append(repo.root, entry(2, explains=BOTH))
    assert lock.verify(repo.root, "accuracy").changes == ()
    repo.commit("explain the flags")
    lock.add(repo.root, "accuracy", subject_only=True)
    repo.commit("subject lock")
    repo.push()
    document = export.export(repo.root, "accuracy", results)
    found = document["flagged"]
    assert [(f["run"], f["entry"]) for f in found] == [
        ("003-other-r1", 2),
        ("006-other-r2", 2),
    ]
    assert found[0]["text"] == entry(2, explains=BOTH)
    assert stored(repo.root)["log_entries"] == [1]
    # a scored run is not refused for the explanation either
    again = tmp_path / "again"
    runner.run(repo.root, "accuracy", again, measurer=PortableMeasurer())


def test_broken_a_normal_entry_after_the_lock_refuses_subject(benched):
    repo, _ = benched()
    append(repo.root, entry(2))
    repo.commit("another entry")
    with pytest.raises(lock.LockError, match="--subject refused"):
        lock.add(repo.root, "accuracy", subject_only=True)


def test_broken_an_explanation_is_not_the_new_entry_of_a_lock(benched):
    repo, _ = benched()
    append(repo.root, entry(2, explains=BOTH))
    repo.commit("explain")
    with pytest.raises(lock.LockError, match="needs a new METHOD_LOG.md entry"):
        lock.add(repo.root, "accuracy.2")


def test_an_explanation_from_before_the_lock_is_not_numbered_in_it(benched):
    """Truths are read from the numbered entries only."""
    earlier = "earlier/003-other-r1, earlier/006-other-r2"  # runs made before
    repo, _ = benched(prepare=lambda root: append(root, entry(2, explains=earlier)))
    assert stored(repo.root)["log_entries"] == [1]
    text = (repo.root / LOG).read_text("utf-8")
    assert methodlog.entry_numbers(text, "accuracy") == (1,)
    assert "Why runs were flagged" not in methodlog.entries_text(text, "accuracy")


def test_broken_a_numbered_entry_that_becomes_an_explanation_differs(benched):
    repo, _ = benched()
    append(repo.root, f"**Explains:** {BOTH}\n")
    changes = lock.verify(repo.root, "accuracy").changes
    assert changes == ("protocol: METHOD_LOG.md entries for accuracy",)


def test_broken_an_explanation_of_another_analysis_does_not_count(benched):
    def second(root):
        path = root / "harness/bench.toml"
        added = '\n[analysis.second]\ninclusion_rule = "none"\n'
        path.write_text(path.read_text("utf-8") + added, encoding="utf-8")

    repo, results = benched("export-flagged", prepare=second)
    append(repo.root, entry(2, explains=BOTH, analysis="second"))
    with pytest.raises(export.ExportError, match="is flagged"):
        export.export(repo.root, "accuracy", results)


@pytest.mark.parametrize(
    "named",
    [
        "results/003-other-r10",
        "old-results/003-other-r1",
        "results/1003-other-r1",
        "Results/003-other-r1",
    ],
)
def test_broken_another_name_explains_nothing(benched, named):
    repo, results = benched("export-flagged")
    append(repo.root, entry(2, explains=f"{named}, results/006-other-r2"))
    with pytest.raises(export.ExportError, match="003-other-r1 is flagged"):
        export.export(repo.root, "accuracy", results)


def test_names_may_be_quoted_and_end_a_sentence():
    text = entry(1, explains="`results/003-other-r1`,\n  my runs/1000-a.b-r12.")
    (found,) = methodlog.parse(text)
    assert methodlog.explained(found) == (
        "results/003-other-r1",
        "my runs/1000-a.b-r12",
    )
    assert methodlog.problems(text, None, None) == []


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("log-explains-with-truth", "an 'Explains' entry takes 'Truth: none'"),
        ("log-explains-not-a-run", "'results/003-other' is not <results>/<run>"),
    ],
)
def test_broken_log_fixture_fails(project, name, why):
    (found,) = methodlog.check(project(name))
    assert found.startswith("entry 2: ") and why in found


@pytest.mark.parametrize(
    "value",
    [
        "",
        "003-other-r1",
        "/003-other-r1",
        "a/results/003-other-r1",
        "../003-other-r1",
        "results/3-other-r1",
        "results/000-other-r1",
        "results/0003-other-r1",
        "results/003-other-r0",
        "results/003--r1",
        "results/003-.x-r1",
        "results/003-other-r1 and more",
        "results/003-other-r1/record.json",
    ],
)
def test_broken_what_cannot_be_a_run_is_refused(value):
    assert methodlog.problems(entry(1, explains=value), None, None)


def test_broken_a_pass_mark_in_an_explanation_is_refused():
    text = entry(1, explains="results/003-other-r1", mark="p < 0.05")
    assert methodlog.problems(text, None, None) == [
        "entry 1: an 'Explains' entry takes 'Pass mark: none'"
    ]


def test_the_export_json_holds_the_text(benched, tmp_path):
    repo, results = benched("export-flagged")
    append(repo.root, entry(2, explains=BOTH))
    export.write(export.export(repo.root, "accuracy", results), tmp_path / "out")
    document = json.loads((tmp_path / "out/export.json").read_text("utf-8"))
    assert "The tool declines." in document["flagged"][0]["text"]


def one_truth(root):
    """The log names `lab` alone; `relatives` is declared and not named."""
    path = root / LOG
    text = path.read_text("utf-8")
    assert "lab, relatives" in text
    path.write_text(text.replace("lab, relatives", "lab"), encoding="utf-8")
    # the two pass marks on pair-conflicts need `relatives`: without it they
    # could never be judged, and `lock add` now refuses them
    bench = root / "harness/bench.toml"
    tables = re.split(r"(?m)^(?=\[)", bench.read_text("utf-8"))
    kept = [t for t in tables if 'measure = "pair-conflicts"' not in t]
    assert len(tables) - len(kept) == 2
    bench.write_text("".join(kept), encoding="utf-8")


def reuse_the_number(root):
    added = (TESTS / "broken/explains-reuses-a-number/entry.md").read_text("utf-8")
    path = root / LOG
    path.write_text(path.read_text("utf-8") + added, encoding="utf-8")


def test_broken_an_explanation_reusing_a_number_selects_no_truth(benched):
    repo, _ = benched(prepare=one_truth)
    reuse_the_number(repo.root)
    loaded = declare.load(repo.root)
    found = truthsets.named_by_log(
        repo.root, "accuracy", loaded.bench, loaded.truths, [1]
    )
    assert [t.truth.id for t in found] == ["lab"]


@pytest.mark.parametrize("reader", ["verify", "score", "export"])
def test_broken_two_entries_of_one_number_are_refused(benched, reader):
    repo, results = benched(prepare=one_truth)
    reuse_the_number(repo.root)
    read = {
        "verify": lambda: lock.verify(repo.root, "accuracy"),
        "score": lambda: score.score(repo.root, "accuracy", results),
        "export": lambda: export.export(repo.root, "accuracy", results),
    }[reader]
    with pytest.raises(lock.LockError, match="two entries numbered 1"):
        read()


def test_broken_a_run_into_an_explained_directory_name_is_refused(benched, tmp_path):
    repo, _ = benched()
    added = TESTS / "broken/explains-before-its-run/entry.md"
    path = repo.root / LOG
    path.write_text(path.read_text("utf-8") + added.read_text("utf-8"), "utf-8")
    repo.commit("explain")
    again = tmp_path / "elsewhere" / "again"
    with pytest.raises(runner.RunError, match="entry 2 .*use a new results directory"):
        runner.run(repo.root, "accuracy", again, measurer=PortableMeasurer())
    assert not again.exists()
    # a pilot run is never exported, so no name is held against it
    runner.run(
        repo.root, "accuracy", again, pilot=True, measurer=PortableMeasurer()
    )


def test_another_analysis_s_explanation_holds_no_directory_name(benched, tmp_path):
    repo, _ = benched()
    append(repo.root, entry(2, explains="again/003-other-r1", analysis="speed"))
    repo.commit("explain")
    again = tmp_path / "again"
    runner.run(repo.root, "accuracy", again, measurer=PortableMeasurer())
    assert again.exists()
