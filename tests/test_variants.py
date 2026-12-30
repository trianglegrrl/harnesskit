"""A tool may have more than one way of running (a variant), each with its own
primary config and its own verdict; and the `better` rule with Holm's
correction over one criterion's tests."""

from types import SimpleNamespace

import pytest
from test_never_evaluated import edited, scoring_project

from harnesskit import cli, criteria, declare, export
from harnesskit.cells import Unit
from harnesskit.declare_model import Criterion
from harnesskit.score import Cell

SECOND = 'threads = 2\nrepetitions = 2\nprimary = false\n'
AS_VARIANT = 'threads = 2\nrepetitions = 2\nprimary = true\nvariant = "threaded"\n'


def rule(**more):
    base = dict(
        measure="conflicts", compare="subject-vs-each", rule="not-worse", a="", b="",
        test="mcnemar-exact", alpha=0.05, margin=None, guard=(),
    )
    return Criterion(**base | more)


BETTER = dict(rule="better", correction="holm")


def units(relations):
    return {f"S{k}": Unit(r) for k, r in enumerate(relations)}


def judged(
    columns, criterion, variants=None, repetitions=None, unreadable=(),
    places=None, later=None,
):
    """One criterion over configs given as columns of relations, one row per
    unit; a dict of columns gives one per truth. A config named `subject...`
    is the subject's; `variants` names the variant of a config that has one;
    `places` gives a config its (dataset, input); `later` gives the column of
    a second repetition."""
    variants, repetitions = variants or {}, repetitions or {}
    places, later = places or {}, later or {}
    cells = tuple(
        Cell(name, name, truth, "independent-data", "pt", repetition, units(column))
        for name, given in columns.items()
        for truth, column in (given if isinstance(given, dict) else {"lab": given}).items()
        for repetition in range(1, repetitions.get(name, 1) + 1)
    )
    cells += tuple(
        Cell(name, name, "lab", "independent-data", "pt", 2, units(column))
        for name, column in later.items()
    )
    where = {name: places.get(name, ("cohort", "in")) for name in columns}
    configs = tuple(
        SimpleNamespace(
            id=name,
            tool="subject" if name.startswith("subject") else name,
            primary=True, input=where[name][1], tree="pt",
            variant=variants.get(name, ""),
        )
        for name in columns
    )
    apart = tuple(c for c in configs if c.id in unreadable)
    cells = tuple(c for c in cells if c.config not in unreadable)
    context = SimpleNamespace(
        analysis=SimpleNamespace(criterion=(criterion,)),
        configs=tuple(c for c in configs if c.id not in unreadable),
        unreadable=apart,
        loaded=SimpleNamespace(bench=SimpleNamespace(subject=SimpleNamespace(id="subject"))),
        dataset=lambda config: where[config.id][0],
    )
    (found,) = criteria.evaluate(SimpleNamespace(context=context, cells=cells), {})
    return found


def column(conflicts, of=12):
    return ["conflict"] * conflicts + ["exact"] * (of - conflicts)


TWO = {"subject-h": "heuristic", "subject-b": "bayesian"}


# declarations


def test_broken_two_primaries_of_one_tool_without_a_variant(tmp_path):
    root = edited(
        scoring_project(tmp_path),
        lambda text: text.replace(SECOND, SECOND.replace("false", "true")),
    )
    assert declare.check(root) == [
        "subject on cohort-raw on pt for accuracy: 2 primary configs; "
        "at most one"
    ]


def test_each_variant_of_a_tool_has_its_own_primary(tmp_path):
    root = edited(scoring_project(tmp_path), lambda t: t.replace(SECOND, AS_VARIANT))
    loaded = declare.load(root)
    assert list(loaded.problems) == []
    variants = {c.id: c.variant for c in loaded.bench.configs}
    assert variants == {"subject": "", "subject-2threads": "threaded", "other": ""}


def test_broken_a_variant_with_no_primary(tmp_path):
    named = SECOND + 'variant = "threaded"\n'
    root = edited(scoring_project(tmp_path), lambda t: t.replace(SECOND, named))
    assert declare.check(root) == [
        "subject (threaded) on cohort-raw for accuracy: 0 primary "
        "configs; one is needed"
    ]


def test_broken_a_variant_that_is_not_a_plain_name(tmp_path):
    spaced = AS_VARIANT.replace('"threaded"', '"two threads"')
    root = edited(scoring_project(tmp_path), lambda t: t.replace(SECOND, spaced))
    (found,) = declare.check(root)
    assert "config subject-2threads: 'variant'" in found and "two threads" in found


HEAD = '[[analysis.accuracy.criterion]]\nmeasure = "conflicts"\ncompare = "subject-vs-each"\n'
CRITERION = HEAD + 'rule = "not-worse"\ntest = "mcnemar-exact"\nalpha = 0.05\n'


def with_rule(tmp_path, text):
    return edited(
        scoring_project(tmp_path), lambda t: t.replace(CRITERION, text, 1)
    )


@pytest.mark.parametrize(
    "lines, problem",
    [
        ('rule = "better"\n', "'test' is required"),
        ('rule = "better"\n', "'correction' is required"),
        (
            'rule = "better"\ntest = "mcnemar-exact"\nalpha = 0.05\n'
            'correction = "bonferroni"\n',
            "'correction' must be 'holm'",
        ),
        (
            'rule = "not-worse"\ncorrection = "holm"\n',
            "'correction' is only for the rule 'better'",
        ),
        ('rule = "better"\ntest = "mcnemar-exact"\ncorrection = "holm"\n', "'alpha' is required"),
    ],
)
def test_broken_a_better_rule_states_its_test_and_its_correction(
    tmp_path, lines, problem
):
    found = declare.check(with_rule(tmp_path, HEAD + lines))
    assert any(p.endswith(problem) for p in found), found


def test_a_better_rule_with_its_test_and_correction_is_accepted(tmp_path):
    lines = 'rule = "better"\ntest = "mcnemar-exact"\nalpha = 0.05\ncorrection = "holm"\n'
    root = with_rule(tmp_path, HEAD + lines)
    loaded = declare.load(root)
    assert list(loaded.problems) == []
    first = loaded.bench.analyses[0].criterion[0]
    assert (first.rule, first.correction) == ("better", "holm")


# verdicts by variant


def test_each_variant_is_compared_with_each_rival_and_has_its_verdict():
    found = judged(
        {"subject-h": column(0), "subject-b": column(10), "r1": column(2), "r2": column(2)},
        rule(test="", alpha=None),
        TWO,
    )
    pairs = [(c["a"], c["b"]) for c in found["comparisons"]]
    assert pairs == [
        ("subject-h", "r1"), ("subject-b", "r1"), ("subject-h", "r2"), ("subject-b", "r2"),
    ]
    assert found["verdict"] == "not met"
    assert found["by_variant"] == [
        {
            "variant": "heuristic",
            "verdict": "met",
            "by_competitor": [{"b": "r1", "verdict": "met"}, {"b": "r2", "verdict": "met"}],
        },
        {
            "variant": "bayesian",
            "verdict": "not met",
            "by_competitor": [
                {"b": "r1", "verdict": "not met"}, {"b": "r2", "verdict": "not met"},
            ],
        },
    ]


def test_a_tool_without_variants_has_one_unnamed_variant():
    found = judged({"subject": column(0), "r1": column(2)}, rule(test="", alpha=None))
    assert found["by_variant"] == [
        {"variant": "", "verdict": "met", "by_competitor": [{"b": "r1", "verdict": "met"}]}
    ]


def test_a_rival_with_variants_is_two_rivals():
    found = judged(
        {"subject": column(1), "r-a": column(2), "r-b": column(0)},
        rule(test="", alpha=None),
        {"r-a": "a", "r-b": "b"},
    )
    assert found["by_competitor"] == [
        {"b": "r-a", "verdict": "met"}, {"b": "r-b", "verdict": "not met"},
    ]


def test_config_vs_config_has_no_variants_to_list():
    found = judged(
        {"subject": column(0), "r1": column(2)},
        rule(compare="config-vs-config", a="subject", b="r1", test="", alpha=None),
    )
    assert "by_variant" not in found


# the better rule


def test_better_is_met_when_the_test_rejects():
    found = judged({"subject": column(0), "r1": column(6)}, rule(**BETTER))
    (comparison,) = found["comparisons"]
    assert comparison["p"] == 0.03125 and comparison["met"] is True
    assert (comparison["family"], comparison["holm_alpha"]) == (1, 0.05)
    assert found["verdict"] == "met (largest p = 0.0312, n = 12; Holm over 1)"


def test_broken_better_is_not_met_when_nothing_is_shown():
    found = judged({"subject": column(0), "r1": column(5)}, rule(**BETTER))
    assert found["comparisons"][0]["p"] == 0.0625
    assert found["verdict"] == "not met"


def test_broken_better_is_not_met_by_being_significantly_worse():
    found = judged({"subject": column(10), "r1": column(0)}, rule(**BETTER))
    (comparison,) = found["comparisons"]
    assert comparison["p"] < 0.01 and comparison["met"] is False
    assert found["verdict"] == "not met"


def test_broken_two_tests_that_each_pass_alone_fail_under_holm():
    columns = {"subject-h": column(0), "subject-b": column(0), "r1": column(6)}
    found = judged(columns, rule(**BETTER), TWO)
    assert [c["p"] for c in found["comparisons"]] == [0.03125, 0.03125]
    assert [c["family"] for c in found["comparisons"]] == [2, 2]
    assert [c["met"] for c in found["comparisons"]] == [False, False]
    assert found["comparisons"][0]["holm_alpha"] == 0.025
    assert found["verdict"] == "not met"


def test_holm_steps_down_so_a_strong_result_carries_a_weaker_one():
    columns = {"subject-h": column(0), "subject-b": column(4), "r1": column(10)}
    found = judged(columns, rule(**BETTER), TWO)
    first, second = found["comparisons"]
    assert (first["p"], first["holm_alpha"], first["met"]) == (0.001953125, 0.025, True)
    assert (second["p"], second["holm_alpha"], second["met"]) == (0.03125, 0.05, True)
    assert found["verdict"] == "met (largest p = 0.0312, n = 12; Holm over 2)"
    assert [v["verdict"] for v in found["by_variant"]] == [
        "met (largest p = 0.00195, n = 12; Holm over 2)",
        "met (largest p = 0.0312, n = 12; Holm over 2)",
    ]


def test_one_variant_may_be_better_and_another_not():
    columns = {"subject-h": column(0), "subject-b": column(5), "r1": column(10)}
    found = judged(columns, rule(**BETTER), TWO)
    assert found["verdict"] == "not met"
    assert [(v["variant"], v["verdict"]) for v in found["by_variant"]] == [
        ("heuristic", "met (largest p = 0.00195, n = 12; Holm over 2)"),
        ("bayesian", "not met"),
    ]


def test_repetitions_are_one_test_of_the_family():
    found = judged(
        {"subject": column(0), "r1": column(6)}, rule(**BETTER), repetitions={"subject": 2}
    )
    assert [c["repetition"] for c in found["comparisons"]] == [1, 2]
    assert [c["family"] for c in found["comparisons"]] == [1, 1]
    assert found["verdict"] == "met (largest p = 0.0312, n = 12; Holm over 1)"


def test_a_guard_is_no_test_of_the_family():
    found = judged(
        {"subject": column(0), "r1": column(6)}, rule(guard=("no-call",), **BETTER)
    )
    own, guard = found["comparisons"]
    assert (own["family"], own["met"]) == (1, True)
    assert guard["measure"] == "no-call" and "family" not in guard


def test_broken_a_comparison_that_cannot_be_made_still_counts_in_the_family():
    """It counts as one test, so leaving it out cannot make the others easier."""
    columns = {
        "subject-h": column(0),
        "subject-b": ["unplaceable"] * 12,
        "r1": column(6),
    }
    found = judged(columns, rule(**BETTER), TWO)
    first, second = found["comparisons"]
    assert (first["family"], first["holm_alpha"], first["met"]) == (2, 0.025, False)
    assert second["met"] is None and second["family"] == 2
    assert found["verdict"] == "not met"


# through a run


def as_variant(root):
    edited(root, lambda text: text.replace(SECOND, AS_VARIANT))


def test_an_export_gives_each_variant_its_rows_and_its_verdict(benched):
    repo, results = benched(prepare=as_variant)
    document = export.export(repo.root, "accuracy", results)
    first = document["criteria"][0]
    assert [v["variant"] for v in first["by_variant"]] == ["", "threaded"]
    assert {(c["a"], c["b"]) for c in first["comparisons"]} == {
        ("subject", "other"), ("subject-2threads", "other"),
    }
    assert document["configurations"]["subject-2threads"]["variant"] == "threaded"
    assert document["configurations"]["subject"]["variant"] == ""
    main = {row["config"] for row in document["main"]["accuracy"]}
    assert {"subject", "subject-2threads", "other"} <= main


def test_the_terminal_names_each_variant():
    found = judged(
        {"subject-h": column(0), "subject-b": column(10), "r1": column(2)},
        rule(test="", alpha=None),
        TWO,
    )
    assert list(cli.verdict_lines(found | {"criterion": 1})) == [
        "criterion 1 (conflicts): not met",
        "  heuristic: met",
        "  bayesian: not met",
    ]


def test_broken_a_variant_that_cannot_read_its_input_is_not_left_out():
    """It was set apart from the figures; its verdict may not vanish with it."""
    columns = {"subject-h": column(0), "subject-b": column(0), "r1": column(2)}
    found = judged(
        columns, rule(test="", alpha=None), TWO, unreadable=("subject-b",)
    )
    assert found["verdict"] == "cannot be evaluated"
    assert [(v["variant"], v["verdict"]) for v in found["by_variant"]] == [
        ("heuristic", "met"),
        ("bayesian", "cannot be evaluated"),
    ]
    second = found["comparisons"][1]
    assert (second["a"], second["reason"]) == (
        "subject-b", "the tool cannot read this input",
    )


def test_broken_an_unreadable_variant_still_counts_in_the_family():
    columns = {"subject-h": column(0), "subject-b": column(0), "r1": column(6)}
    found = judged(columns, rule(**BETTER), TWO, unreadable=("subject-b",))
    first = found["comparisons"][0]
    assert (first["family"], first["holm_alpha"], first["met"]) == (2, 0.025, False)
    assert found["verdict"] == "not met"


# a variant is owed a comparison with every rival

PLAIN = rule(test="", alpha=None)
NO_B = "no single primary of the subject's variant bayesian to compare with"
ON_E = ("thinned", "in-e")


def verdicts(found):
    return [(v["variant"], v["verdict"]) for v in found["by_variant"]]


def test_broken_a_variant_run_only_on_another_dataset_is_not_left_out():
    columns = {"subject-h": column(0), "subject-b": column(12), "r1": column(2)}
    found = judged(columns, PLAIN, TWO, places={"subject-b": ON_E})
    assert found["verdict"] == "cannot be evaluated"
    assert verdicts(found) == [("heuristic", "met"), ("bayesian", "cannot be evaluated")]
    missing = found["comparisons"][1]
    assert (missing["variant"], missing["b"], missing["reason"]) == ("bayesian", "r1", NO_B)
    assert "a" not in missing


def test_broken_a_variant_missing_on_one_of_two_datasets_is_named_there():
    columns = {
        "subject-h": column(0), "subject-h-e": column(0), "subject-b": column(0),
        "r1": column(2), "r2": column(2),
    }
    variants = TWO | {"subject-h-e": "heuristic"}
    found = judged(
        columns, PLAIN, variants, places={"subject-h-e": ON_E, "r2": ON_E}
    )
    assert found["verdict"] == "cannot be evaluated"
    heuristic, bayesian = found["by_variant"]
    assert heuristic["verdict"] == "met"
    assert bayesian["by_competitor"] == [
        {"b": "r1", "verdict": "met"}, {"b": "r2", "verdict": "cannot be evaluated"},
    ]


def test_broken_a_variant_with_two_primaries_that_fit_no_better_is_its_own_gap():
    columns = {
        "subject-h": column(0), "subject-b": column(0), "subject-b2": column(0),
        "r1": column(2),
    }
    variants = TWO | {"subject-b2": "bayesian"}
    places = {"subject-b": ("cohort", "x"), "subject-b2": ("cohort", "y")}
    found = judged(columns, PLAIN, variants, places=places)
    assert verdicts(found) == [("heuristic", "met"), ("bayesian", "cannot be evaluated")]


def test_the_primary_on_the_rivals_input_is_the_one_compared():
    columns = {
        "subject-h": column(0), "subject-b": column(12), "subject-b2": column(0),
        "r1": column(2),
    }
    variants = TWO | {"subject-b2": "bayesian"}
    found = judged(columns, PLAIN, variants, places={"subject-b": ("cohort", "x")})
    assert [(c["a"], c["b"]) for c in found["comparisons"]] == [
        ("subject-h", "r1"), ("subject-b2", "r1"),
    ]
    assert found["verdict"] == "met"


def test_two_variants_with_no_primary_are_two_tests_of_the_family():
    columns = {
        "subject-h": column(0), "subject-b": column(0), "subject-c": column(0),
        "r1": column(10),
    }
    variants = TWO | {"subject-c": "third"}
    places = {"subject-b": ON_E, "subject-c": ON_E}
    found = judged(columns, rule(**BETTER), variants, places=places)
    assert [c["family"] for c in found["comparisons"]] == [3, 3, 3]


def test_a_subject_with_no_primary_at_all_reads_as_before():
    found = judged({"subject": column(0), "r1": column(2)}, PLAIN, places={"subject": ON_E})
    (comparison,) = found["comparisons"]
    assert comparison["reason"] == "no single primary of the subject to compare with"
    assert verdicts(found) == [("", "cannot be evaluated")]


# more of the better rule


def test_better_on_a_measure_where_more_is_better():
    exact = rule(measure="exact", **BETTER)
    won = judged({"subject": column(0), "r1": column(6)}, exact)
    assert won["verdict"] == "met (largest p = 0.0312, n = 12; Holm over 1)"
    lost = judged({"subject": column(10), "r1": column(0)}, exact)
    assert lost["verdict"] == "not met"


def test_repetitions_are_taken_at_their_largest_p():
    found = judged(
        {"subject": column(0), "r1": column(10)}, rule(**BETTER),
        later={"subject": column(0), "r1": column(6)},
    )
    assert [c["p"] for c in found["comparisons"]] == [0.001953125, 0.03125]
    assert found["verdict"] == "met (largest p = 0.0312, n = 12; Holm over 1)"
    weaker = judged(
        {"subject": column(0), "r1": column(10)}, rule(**BETTER),
        later={"subject": column(0), "r1": column(5)},
    )
    assert weaker["verdict"] == "not met"


def test_broken_one_repetition_that_is_worse_is_not_better():
    found = judged(
        {"subject": column(0), "r1": column(10)}, rule(**BETTER),
        later={"subject": column(10), "r1": column(0)},
    )
    assert found["verdict"] == "not met"


def test_each_truth_is_a_test_of_the_family():
    two = {"lab": column(0), "field": column(0)}
    rival = {"lab": column(6), "field": column(6)}
    found = judged({"subject": two, "r1": rival}, rule(**BETTER))
    assert [c["family"] for c in found["comparisons"]] == [2, 2]
    assert found["verdict"] == "not met"  # 0.0312 each, held to 0.025


def test_the_order_of_declaration_does_not_decide_which_is_tested_first():
    """Holm takes the smallest p first: the weaker result is listed first."""
    columns = {"subject-b": column(4), "subject-h": column(0), "r1": column(10)}
    found = judged(columns, rule(**BETTER), TWO)
    assert [(c["a"], c["holm_alpha"], c["met"]) for c in found["comparisons"]] == [
        ("subject-b", 0.05, True), ("subject-h", 0.025, True),
    ]


def test_broken_a_repetition_that_could_not_be_tested_leaves_it_open():
    found = judged(
        {"subject": column(0), "r1": column(12)}, rule(**BETTER),
        later={"subject": ["unplaceable"] * 12, "r1": column(12)},
    )
    first, second = found["comparisons"]
    assert (first["met"], first["reason"]) == (
        None, "another repetition could not be tested",
    )
    assert second["met"] is None
    assert found["verdict"] == "cannot be evaluated"


def test_broken_a_repetition_that_lost_is_not_excused_by_one_untested():
    found = judged(
        {"subject": column(12), "r1": column(0)}, rule(**BETTER),
        later={"subject": ["unplaceable"] * 12, "r1": column(0)},
    )
    assert found["comparisons"][0]["met"] is False
    assert found["verdict"] == "not met"


def test_broken_a_better_rule_takes_no_guard_on_its_own_measure(tmp_path):
    lines = (
        'rule = "better"\ntest = "mcnemar-exact"\nalpha = 0.05\n'
        'correction = "holm"\nguard = ["conflicts"]\n'
    )
    found = declare.check(with_rule(tmp_path, HEAD + lines))
    assert found == [
        "analysis accuracy: criterion #1: 'guard' may not name the criterion's "
        "own measure where the rule is 'better'"
    ]
    kept = 'rule = "not-worse"\ntest = "mcnemar-exact"\nalpha = 0.05\nguard = ["conflicts"]\n'
    assert declare.check(with_rule(tmp_path / "again", HEAD + kept)) == []


def test_broken_bench_check_names_the_variant_that_has_no_primary_to_compare(
    tmp_path, capsys
):
    """`subject-2threads` becomes a variant that runs on its own dataset."""
    other = (
        '\n[[dataset]]\nid = "cohort-2"\npublic = true\n'
        'manifest = "data/cohort.sha256"\nsamples = "data/cohort.samples"\n'
        '\n[[input]]\nid = "cohort-2-raw"\ndataset = "cohort-2"\ntools = ["subject"]\n'
        'format = "txt"\nmade_by = "as published"\nmanifest = "data/cohort.sha256"\n'
    )
    moved = 'input = "cohort-2-raw"\ntree = "pt"\n' + AS_VARIANT
    root = edited(
        scoring_project(tmp_path),
        lambda text: text.replace('input = "cohort-raw"\ntree = "pt"\n' + SECOND, moved)
        + other,
    )
    assert cli.main(["bench", "check", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert (
        "criterion 1 (conflicts): no single primary of the subject's variant "
        "threaded to compare with other"
    ) in out
