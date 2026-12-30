"""A conflict needs two placed calls: a side with nothing placed is not a
comparison that was met (issue 10)."""

import dataclasses
from types import SimpleNamespace

from conftest import TESTS
from test_criteria import RULE, judged

from harnesskit import criteria
from harnesskit.cells import Unit
from harnesskit.score import Cell

NONE_BY_BOTH = "no unit was placed by both"
PLACED = ("a_placed", "b_placed", "both_placed")


def placed(comparison):
    return tuple(comparison[key] for key in PLACED)


def rule(**changed):
    return dataclasses.replace(RULE, **changed)


def test_broken_a_rival_with_nothing_placed_is_not_a_met_comparison():
    text = (TESTS / "broken/criterion-nothing-placed/units.tsv").read_text("utf-8")
    rows = [line.split("\t") for line in text.splitlines() if not line.startswith("#")]
    found = judged([(subject, rival, int(count)) for subject, rival, count in rows])
    assert found["verdict"] == "cannot be evaluated"
    (comparison,) = found["comparisons"]
    assert (comparison["met"], comparison["reason"]) == (None, NONE_BY_BOTH)
    assert (comparison["n"], *placed(comparison)) == (99, 99, 0, 0)


def test_a_subject_with_conflicts_does_not_lose_to_nothing_placed_either():
    """Before, 10 conflicts against 99 unplaceable calls read "not met"."""
    found = judged([("conflict", "unplaceable", 10), ("exact", "unplaceable", 89)])
    assert found["verdict"] == "cannot be evaluated"
    assert found["comparisons"][0]["reason"] == NONE_BY_BOTH


def test_two_sides_that_placed_different_samples_are_not_compared():
    found = judged([("exact", "no call", 5), ("unplaceable", "conflict", 5)])
    assert found["verdict"] == "cannot be evaluated"
    assert placed(found["comparisons"][0]) == (5, 5, 0)


def test_one_unit_placed_by_both_is_compared_and_the_counts_are_shown():
    found = judged([("exact", "exact", 1), ("exact", "unplaceable", 98)])
    (comparison,) = found["comparisons"]
    assert found["verdict"] == "not shown worse (p = 1, n = 99)"
    assert (comparison["met"], *placed(comparison)) == (True, 99, 1, 1)


def test_pair_conflicts_follow_the_same_rule():
    found = judged(
        [("same", "unplaceable", 4)],
        rule(measure="pair-conflicts"),
        kind="pair-consistency",
    )
    assert found["verdict"] == "cannot be evaluated"
    assert found["comparisons"][0]["reason"] == NONE_BY_BOTH


def test_unplaceable_calls_are_the_result_where_they_are_what_is_counted():
    for measure in ("unplaceable", "no-call", "failed"):
        found = judged([("exact", "unplaceable", 9)], rule(measure=measure))
        (comparison,) = found["comparisons"]
        assert comparison["met"] is True, measure
        assert placed(comparison) == (9, 0, 0)
    unplaceable = judged([("exact", "unplaceable", 9)], rule(measure="unplaceable"))
    assert unplaceable["comparisons"][0]["b_value"] == 9


def test_a_subject_that_places_nothing_still_fails_on_exact():
    plain = rule(measure="exact", test="", alpha=None)
    found = judged([("unplaceable", "exact", 5)], plain)
    assert found["verdict"] == "not met"


def versus_each(rivals):
    """A subject-vs-each criterion: the subject exact on 6 samples, each rival
    with one relation for all of them."""
    names = ["subject", *rivals]
    relations = {"subject": "exact"} | rivals
    cells = tuple(
        Cell(
            name,
            name,
            "lab",
            "independent-data",
            "pt",
            1,
            {f"S{k}": Unit(relations[name]) for k in range(6)},
        )
        for name in names
    )
    configs = tuple(
        SimpleNamespace(
            id=name, tool=name, primary=True, input="in", tree="pt", variant=""
        )
        for name in names
    )
    bench = SimpleNamespace(subject=SimpleNamespace(id="subject"))
    context = SimpleNamespace(
        analysis=SimpleNamespace(criterion=(rule(compare="subject-vs-each"),)),
        configs=configs,
        unreadable=(),
        loaded=SimpleNamespace(bench=bench),
        dataset=lambda config: "cohort",
    )
    (found,) = criteria.evaluate(SimpleNamespace(context=context, cells=cells), {})
    return found


def test_one_rival_with_nothing_placed_does_not_hide_the_verdict_on_another():
    found = versus_each({"rival": "exact", "unplaced": "unplaceable"})
    assert found["verdict"] == "cannot be evaluated"
    assert found["by_competitor"] == [
        {"b": "rival", "verdict": "not shown worse (p = 1, n = 6)"},
        {"b": "unplaced", "verdict": "cannot be evaluated"},
    ]


def test_a_failed_comparison_is_named_with_its_rival():
    found = versus_each({"rival": "exact", "unplaced": "unplaceable"})
    assert [v["b"] for v in found["by_competitor"]] == ["rival", "unplaced"]
    config = judged([("exact", "exact", 3)])
    assert config["by_competitor"] == [
        {"b": "rival", "verdict": "not shown worse (p = 1, n = 3)"}
    ]
