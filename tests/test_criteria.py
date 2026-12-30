"""A not-worse criterion that too few samples cannot test."""

from types import SimpleNamespace

from conftest import TESTS

from harnesskit import criteria
from harnesskit.cells import Unit
from harnesskit.declare_model import Criterion
from harnesskit.score import Cell

RULE = Criterion(
    measure="conflicts",
    compare="config-vs-config",
    rule="not-worse",
    a="subject",
    b="rival",
    test="mcnemar-exact",
    alpha=0.05,
    margin=None,
    guard=(),
)
WORDED = "not shown worse (p = {}, n = {})"


def judged(groups, rule=RULE, kind="independent-data"):
    """The criterion's entry for (subject, rival, samples) groups of relations."""
    units = {"subject": {}, "rival": {}}
    for subject, rival, count in groups:
        for _ in range(count):
            key = f"S{len(units['subject'])}"
            units["subject"][key], units["rival"][key] = Unit(subject), Unit(rival)
    cells = tuple(
        Cell(config, config, "lab", kind, "pt", 1, units[config])
        for config in units
    )
    analysis = SimpleNamespace(criterion=(rule,))
    context = SimpleNamespace(analysis=analysis, unreadable=())
    (found,) = criteria.evaluate(SimpleNamespace(context=context, cells=cells), {})
    return found


def test_broken_too_few_samples_to_reach_alpha():
    text = (TESTS / "broken/criterion-too-few-samples/units.tsv").read_text("utf-8")
    rows = [line.split("\t") for line in text.splitlines() if not line.startswith("#")]
    found = judged([(subject, rival, int(count)) for subject, rival, count in rows])
    assert found["verdict"] == (
        "cannot be evaluated: too few samples for this test"
    )
    (comparison,) = found["comparisons"]
    assert (comparison["met"], comparison["p"], comparison["n"]) == (None, 0.125, 4)
    assert comparison["reason"] == "too few samples for this test"


def test_all_units_count_not_the_discordant_ones():
    found = judged([("conflict", "exact", 1), ("exact", "exact", 999)])
    assert found["verdict"] == WORDED.format("1", 1000)


def test_not_shown_worse_gives_p_and_n():
    groups = [("conflict", "exact", 12), ("exact", "conflict", 5), ("exact", "exact", 83)]
    found = judged(groups)
    assert found["verdict"] == WORDED.format("0.143", 100)
    assert found["comparisons"][0]["met"] is True


def test_few_samples_where_the_subject_is_not_worse_is_met():
    found = judged([("exact", "conflict", 4)])
    assert found["verdict"] == WORDED.format("0.125", 4)


def test_six_samples_can_reach_alpha_and_fail():
    assert judged([("conflict", "exact", 6)])["verdict"] == "not met"


def test_without_a_test_the_word_stays_met():
    plain = Criterion(**vars(RULE) | {"test": "", "alpha": None})
    assert judged([("exact", "exact", 4)], plain)["verdict"] == "met"


# 8 exact against 12 passes a margin of half; the 4 conflicts against none are
# worse, and pass the guard only because p = 0.125
GUARDED = Criterion(
    **vars(RULE)
    | {"measure": "exact", "rule": "within-margin", "margin": 0.5}
    | {"guard": ("conflicts",)}
)
WORSE = [("conflict", "exact", 4), ("exact", "exact", 8)]
NAMED = "conflicts not shown worse (p = 0.125, n = 12)"


def test_broken_a_guard_observed_worse_is_named_beside_met():
    assert judged(WORSE, GUARDED)["verdict"] == f"met; {NAMED}"


def test_a_guard_that_is_not_worse_leaves_met():
    assert judged([("exact", "exact", 12)], GUARDED)["verdict"] == "met"


def test_broken_a_worse_guard_is_named_beside_a_tested_measure():
    rule = Criterion(**vars(GUARDED) | {"rule": "not-worse", "margin": None})
    groups = [*WORSE, ("exact", "unplaceable", 4)]  # as many exact as the rival
    found = judged(groups, rule)["verdict"]
    guard = "p = 0.125, n = 16"  # the smallest p of all, so it heads too
    assert found == f"not shown worse ({guard}); conflicts not shown worse ({guard})"


DETAIL = Criterion(**vars(RULE) | {"measure": "detail", "test": "", "alpha": None})


def placed(subject, rival):
    """The detail entry for two cells' units, given by key."""
    cells = tuple(
        Cell(config, config, "lab", "pair-consistency", "pt", 1, units)
        for config, units in (("subject", subject), ("rival", rival))
    )
    analysis = SimpleNamespace(criterion=(DETAIL,))
    context = SimpleNamespace(analysis=analysis, unreadable=())
    (found,) = criteria.evaluate(SimpleNamespace(context=context, cells=cells), {})
    (comparison,) = found["comparisons"]
    return found["verdict"], comparison


def numbers(comparison, *names):
    return tuple(comparison.get(name) for name in names)


def test_broken_detail_is_not_better_for_declining_the_shallow_samples():
    path = TESTS / "broken/criterion-detail-easier-samples/units.tsv"
    subject, rival = {}, {}
    for number, line in enumerate(path.read_text("utf-8").splitlines()):
        if line.startswith("#"):
            continue
        fields = line.split("\t")
        for units, (relation, depth) in ((subject, fields[:2]), (rival, fields[2:])):
            units[f"S{number}"] = Unit(relation, None if depth == "-" else float(depth))
    verdict, found = placed(subject, rival)
    assert verdict == "not met"
    assert numbers(found, "a_value", "b_value") == (1.9, 2.0)
    assert numbers(found, "n", "a_only_placed", "b_only_placed") == (10, 0, 2)


def test_detail_leaves_out_a_pair_with_one_placed_call():
    """Its depth is that of the one call, which is not the pair's."""
    subject = {"a+b": Unit("same", 2.0), "c+d": Unit("same", 3.0)}
    rival = {"a+b": Unit("same", 2.0), "c+d": Unit("no call", 1.0)}
    verdict, found = placed(subject, rival)
    assert verdict == "met"
    assert numbers(found, "a_value", "b_value") == (2.0, 2.0)
    assert numbers(found, "n", "a_only_placed", "b_only_placed") == (1, 1, 0)


def test_detail_with_no_unit_placed_by_both_is_not_judged():
    verdict, found = placed({"S1": Unit("exact", 2.0)}, {"S1": Unit("failed")})
    assert verdict == "cannot be evaluated"
    assert found["reason"] == "no unit was placed by both"
    assert numbers(found, "n", "a_only_placed", "b_only_placed") == (0, 1, 0)


def test_broken_detail_over_different_units_is_not_judged():
    verdict, found = placed({"S1": Unit("exact", 2.0)}, {"S2": Unit("exact", 2.0)})
    assert verdict == "cannot be evaluated"
    assert found["reason"] == "the two cover different samples or pairs"
