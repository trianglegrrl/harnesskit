"""Draft 3.2 of the declarations (SPEC section 1)."""

import shutil
from pathlib import Path

import pytest

from harnesskit import declare

TESTS = Path(__file__).parent


@pytest.fixture
def full(tmp_path):
    """The passing project with every 3.2 table; `broken` is laid over it."""

    def make(broken=None):
        root = tmp_path / "project"
        shutil.copytree(TESTS / "ok" / "project", root)
        shutil.copytree(TESTS / "ok" / "schema32", root, dirs_exist_ok=True)
        if broken:
            assert (TESTS / "broken" / broken).is_dir()
            shutil.copytree(TESTS / "broken" / broken, root, dirs_exist_ok=True)
        return root

    return make


def test_the_passing_project(full):
    loaded = declare.load(full())
    assert (list(loaded.problems), list(loaded.placeholders)) == ([], [])
    bench = loaded.bench
    built = next(t for t in bench.trees if t.id == "built-in")
    assert built.artefact.path == "tools/graph.bin"
    assert built.built_in == ("betacall", "graph")
    assert [c.id for c in bench.converters] == ["caller"]
    called = next(i for i in bench.inputs if i.id == "cohort-called")
    assert (called.made_by, called.from_input) == ("caller", "cohort-vcf")
    first, second = bench.analyses[0].criterion
    assert (first.measure, first.guard) == ("conflicts", ("detail", "no-call"))
    assert (second.a, second.margin) == ("betacall-vcf", 0.1)
    assert loaded.truths[-1].config_pairs == (("betacall-other", "betacall-vcf"),)


@pytest.mark.parametrize(
    "name, problem",
    [
        ("two-primaries-one-tree", "on reftree-2-betacall for speed-accuracy: 2 primary"),
        ("converter-no-settings", "converter caller: 'settings_source' is required"),
        ("converter-unhashed-script", "converter caller: run names scorer2.py, which is not hashed"),
        ("converter-uses-install", "converter caller: run uses unknown '{install}'"),
        ("converter-unknown", "input cohort-called: converter 'ghost' is not declared"),
        ("converter-no-source-input", "input cohort-called: 'from_input' is required"),
        ("converter-cycle", "input cohort-called: 'from_input' leads back to itself"),
        ("input-made-by-list", "input cohort-called: 'made_by' must be a string"),
        ("built-in-tree-no-resource", "tree built-in: tool 'betacall' has no resource 'absent'"),
        ("built-in-tree-no-differences", "tree built-in: needs 'differences' or 'differences_unknown'"),
        ("tree-both-differences", "tree built-in: needs 'differences' or 'differences_unknown'"),
        ("terms-state-unknown", "'terms_state' must be 'cleared' or 'approval-pending'"),
        ("criterion-unknown-measure", "'measure' must be"),
        ("criterion-no-margin", "'margin' is required"),
        ("criterion-config-not-declared", "config 'ghost' is not a config of speed-accuracy"),
        ("criterion-test-without-alpha", "'alpha' is required"),
        ("criterion-unknown-guard", "'guard' names unknown measure 'mood'"),
        ("canary-floor-out-of-range", "'canary_conflict_floor' must be a number from 0 to 1"),
        ("scoring-tree-without-mapping", "tree reftree-2: a scoring tree needs 'mapping'"),
        ("config-pairs-not-pairs", "'config_pairs' must be a list of pairs"),
    ],
)
def test_broken_fixture_fails(full, name, problem):
    found = declare.check(full(name))
    assert any(problem in p for p in found), found


def test_an_empty_required_list_is_a_placeholder(full):
    loaded = declare.load(full("required-list-empty"))
    assert "input cohort-called: tools = []" in loaded.placeholders
    assert not any("'tools' is required" in p for p in loaded.problems)


def test_a_placeholder_is_not_also_reported_as_missing(full):
    root = full("per-sample-sample-files-todo")
    loaded = declare.load(root)
    assert 'input cohort-vcf: sample_files = "TODO"' in loaded.placeholders
    unfilled = [p for p in loaded.problems if "needs sample_files" in p]
    assert [p.partition(":")[0] for p in unfilled] == ["input cohort-called"]


def test_each_problem_is_said_once(full):
    root = full("scoring-tree-without-mapping")
    bench = root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    second = '[analysis.again]\nscoring_trees = ["reftree-2"]\ninclusion_rule = "x"\n\n[[converter]]'
    bench.write_text(text.replace("[[converter]]", second), encoding="utf-8")
    found = declare.check(root)
    assert len(found) == len(set(found))
