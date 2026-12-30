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


def judged(columns, criterion, variants=None, repetitions=None, unreadable=()):
    """One criterion over configs given as columns of relations, one row per
    unit. A config named `subject...` is the subject's; `variants` names the
    variant of a config that has one."""
    variants, repetitions = variants or {}, repetitions or {}
    cells = tuple(
        Cell(name, name, "lab", "independent-data", "pt", repetition,
             {f"S{k}": Unit(r) for k, r in enumerate(relations)})
        for name, relations in columns.items()
        for repetition in range(1, repetitions.get(name, 1) + 1)
    )
    configs = tuple(
        SimpleNamespace(
            id=name,
            tool="subject" if name.startswith("subject") else name,
            primary=True, input="in", tree="pt", variant=variants.get(name, ""),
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
        dataset=lambda config: "cohort",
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
    """The family is fixed by what was declared, not by what could be tested."""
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
