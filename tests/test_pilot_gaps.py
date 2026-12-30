"""Gaps met in the first pilot of a real project."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_schema32 import full  # noqa: F401

from harnesskit import apart, declare, export, lock, methodlog

BUILT_IN = (
    'adapted_from = "reftree-2"\ndifferences_unknown = "the graph cannot be read"\n'
)


def edit(root: Path, old: str, new: str) -> None:
    path = root / "harness/bench.toml"
    text = path.read_text("utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_a_built_in_tree_need_not_be_adapted_from_another(full):
    """A tool's own tree may derive from no declared tree at all."""
    root = full()
    edit(root, BUILT_IN, "")
    loaded = declare.load(root)
    assert (list(loaded.problems), list(loaded.placeholders)) == ([], [])
    built = next(t for t in loaded.bench.trees if t.id == "built-in")
    assert (built.adapted_from, built.differences_unknown) == ("", "")


def test_broken_differences_of_a_built_in_tree_need_what_it_differs_from(full):
    assert declare.check(full("built-in-tree-differences-no-source")) == [
        "tree built-in: 'differences_unknown' needs 'adapted_from'"
    ]


def test_broken_an_adapted_built_in_tree_still_says_how_it_differs(full):
    root = full()
    edit(root, BUILT_IN, 'adapted_from = "reftree-2"\n')
    assert declare.check(root) == [
        "tree built-in: needs 'differences' or 'differences_unknown'"
    ]


def test_the_export_names_a_built_in_tree_declared_as_not_adapted(tmp_path):
    def tree(name, **more):
        base = dict(adapted_from="", differences="", differences_unknown="", built_in=None)
        return SimpleNamespace(id=name, **base | more)

    trees = (
        tree("plain"),
        tree("own", built_in=("tool", "graph")),
        tree("derived", built_in=("tool", "g2"), adapted_from="plain",
             differences_unknown="cannot be read"),
        tree("unused", built_in=("tool", "g3")),
    )
    context = SimpleNamespace(
        configs=[SimpleNamespace(tree=name) for name in ("plain", "own", "derived")],
        analysis=SimpleNamespace(scoring_trees=("plain",)),
        loaded=SimpleNamespace(bench=SimpleNamespace(trees=trees)),
    )
    assert list(apart.trees(tmp_path, context)) == [
        {"tree": "own", "adapted_from": "", "differences": "",
         "differences_unknown": "", "built_in": True},
        {"tree": "derived", "adapted_from": "plain", "differences": "",
         "differences_unknown": "cannot be read"},
    ]


# A later entry of the method log can take a truth away from its analysis.

LOG = "METHOD_LOG.md"
FIRST = (
    "## 1. Compare accuracy (2026-12-20)\n**Analysis:** accuracy\n**Plan:** new\n"
    "**Now:** Run.\n**Reason:** None yet.\n**Known before the change:** nothing\n"
    "**Truth:** lab, relatives\n**Pass mark:** as declared\n**After a result:** no\n"
)


def dropping(number=2, drops="relatives", truth="none", analysis="accuracy", more=""):
    return (
        f"\n## {number}. Leave a truth out (2026-12-21)\n**Analysis:** {analysis}\n"
        "**Plan:** as entry 1\n**Now:** The pairs are not used.\n"
        "**Reason:** The pairs file was wrong.\n**Known before the change:** a pilot\n"
        f"**Truth:** {truth}\n**Pass mark:** as declared\n**After a result:** yes\n"
        f"**Drops truth:** {drops}\n{more}"
    )


def log_problems(text):
    return methodlog.problems(text, {"accuracy", "speed"}, {"lab", "relatives"})


def test_a_later_entry_may_drop_a_truth_an_earlier_one_named():
    assert log_problems(FIRST + dropping()) == []
    entries = methodlog.parse(FIRST + dropping())
    assert methodlog.standing_truths(entries, "accuracy", [1, 2]) == (
        ("lab",),
        ({"truth": "relatives", "entry": 2, "after_a_result": "yes"},),
    )


def test_an_entry_no_lock_holds_drops_nothing():
    entries = methodlog.parse(FIRST + dropping())
    assert methodlog.standing_truths(entries, "accuracy", [1]) == (
        ("lab", "relatives"),
        (),
    )


def test_a_truth_named_again_after_it_was_dropped_stands():
    text = FIRST + dropping() + dropping(3, drops="lab", truth="relatives")
    assert log_problems(text) == []
    names, dropped = methodlog.standing_truths(
        methodlog.parse(text), "accuracy", [1, 2, 3]
    )
    assert names == ("relatives",)
    assert [d["truth"] for d in dropped] == ["lab"]


@pytest.mark.parametrize(
    "text, problem",
    [
        (
            dropping(1),
            "'Drops truth': no earlier entry of accuracy names 'relatives'",
        ),
        (
            FIRST + dropping(analysis="speed"),
            "'Drops truth': no earlier entry of speed names 'relatives'",
        ),
        (
            FIRST + dropping() + dropping(3),
            "'Drops truth': no earlier entry of accuracy names 'relatives'",
        ),
        (
            FIRST + dropping(truth="relatives"),
            "'relatives' is in both 'Truth' and 'Drops truth'",
        ),
        (FIRST + dropping(drops="none"), "'Drops truth' names no truth"),
        (
            FIRST + dropping(more="**Explains:** results/003-other-r1\n"),
            "an 'Explains' entry takes no 'Drops truth'",
        ),
    ],
)
def test_broken_a_drop_that_cannot_be_meant(text, problem):
    found = log_problems(text)
    assert [p.split(": ", 1)[1] for p in found if "rops truth" in p or "ghost" in p] == [
        problem
    ]


def without_pairs(root):
    """Entry 2 drops `relatives`; the two pass marks that need it go too."""
    log = root / LOG
    log.write_text(log.read_text("utf-8") + dropping(), encoding="utf-8")
    bench = root / "harness/bench.toml"
    tables = re.split(r"(?m)^(?=\[)", bench.read_text("utf-8"))
    kept = [t for t in tables if 'measure = "pair-conflicts"' not in t]
    assert len(tables) - len(kept) == 2
    bench.write_text("".join(kept), encoding="utf-8")


def test_a_dropped_truth_is_not_scored_and_the_export_says_so(benched):
    repo, results = benched(prepare=without_pairs)
    assert lock.current(repo.root, "accuracy")[1]["log_entries"] == [1, 2]
    document = export.export(repo.root, "accuracy", results)
    assert [t["id"] for t in document["truths"]] == ["lab"]
    assert document["dropped_truths"] == [
        {"truth": "relatives", "entry": 2, "after_a_result": "yes"}
    ]


def test_an_export_with_nothing_dropped_says_so(benched):
    repo, results = benched()
    assert export.export(repo.root, "accuracy", results)["dropped_truths"] == []


def test_broken_a_drop_of_an_unknown_truth_is_named_twice_over():
    assert log_problems(FIRST + dropping(drops="ghost")) == [
        "entry 2: truth id 'ghost' is not in truth.toml",
        "entry 2: 'Drops truth': no earlier entry of accuracy names 'ghost'",
    ]


def test_broken_a_drop_added_after_the_lock_changes_nothing_in_the_export(benched):
    """The export may not call a truth dropped while it is still scored."""
    repo, results = benched()
    log = repo.root / LOG
    log.write_text(log.read_text("utf-8") + dropping(), encoding="utf-8")
    document = export.export(repo.root, "accuracy", results)
    assert [t["id"] for t in document["truths"]] == ["lab", "relatives"]
    assert document["dropped_truths"] == []
