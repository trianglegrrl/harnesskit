"""A criterion that could never get a verdict is named before the run
(issue 8): a warning from `bench check`, a refusal from `lock add`."""

import os
import re
import shutil
from types import SimpleNamespace

import pytest
from conftest import TESTS, Repo

from harnesskit import cli, declare, lock, pairing

PAIRS = "criterion {} (pair-conflicts): no truth {}yields this for both subject and other"
SECOND_DATASET = """
[[dataset]]
id = "cohort-2"
public = true
manifest = "data/cohort.sha256"
samples = "data/cohort.samples"

[[input]]
id = "cohort-2-raw"
dataset = "cohort-2"
tools = ["other"]
format = "txt"
made_by = "as published"
manifest = "data/cohort.sha256"

[[config]]
id = "other-2"
analysis = ["accuracy"]
tool = "other"
input = "cohort-2-raw"
tree = "pt"
threads = 1
repetitions = 1
primary = true
"""


def scoring_project(tmp_path, *broken, base="score-project"):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / base, root)
    for name in broken:
        assert (TESTS / "broken" / name).is_dir()
        shutil.copytree(TESTS / "broken" / name, root, dirs_exist_ok=True)
    return root


def check(root, capsys):
    code = cli.main(["bench", "check", "--root", str(root)])
    return code, capsys.readouterr().out.splitlines()


@pytest.fixture
def committed(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def make(root):
        repo = Repo(root, tmp_path / "remote.git")
        repo.commit("project")
        return repo

    return make


def test_broken_bench_check_warns_of_a_measure_no_declared_truth_yields(
    tmp_path, capsys
):
    root = scoring_project(tmp_path, "criterion-no-declared-truth")
    code, lines = check(root, capsys)
    assert [n for n in lines if "criterion" in n] == [
        f"warning: analysis accuracy: {PAIRS.format(n, 'declared ')}" for n in (3, 4)
    ]
    assert code == 0 and lines[-1] == "bench check: ok"


def test_broken_lock_add_refuses_a_measure_no_declared_truth_yields(
    tmp_path, committed
):
    repo = committed(scoring_project(tmp_path, "criterion-no-declared-truth"))
    with pytest.raises(lock.LockError, match="criterion 3 .pair-conflicts.: no truth"):
        lock.add(repo.root, "accuracy")


def test_broken_lock_add_refuses_a_truth_the_log_does_not_name(
    tmp_path, committed, capsys
):
    """The truth is declared, so `bench check` cannot see it: the log decides."""
    root = scoring_project(tmp_path, "criterion-truth-not-in-log")
    code, lines = check(root, capsys)
    assert code == 0 and not [n for n in lines if "criterion" in n]
    repo = committed(root)
    said = PAIRS.format(3, "named in the method log ")
    with pytest.raises(lock.LockError) as refused:
        lock.add(repo.root, "accuracy")
    assert said in str(refused.value)


def test_a_subject_relock_is_not_refused_for_it(tmp_path, committed, monkeypatch):
    """A project locked before this check can still follow a subject change."""
    repo = committed(scoring_project(tmp_path, "criterion-truth-not-in-log"))
    with monkeypatch.context() as patch:
        patch.setattr(pairing, "unevaluable", lambda *args: [])
        lock.add(repo.root, "accuracy")
    repo.commit("lock")
    assert lock.add(repo.root, "accuracy", subject_only=True).name == "accuracy.2.json"
    log = repo.root / "METHOD_LOG.md"
    entry = log.read_text("utf-8").split("## 1. Compare accuracy (2026-12-20)")[1]
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(f"\n## 2. Again (2026-12-21){entry}")
    repo.commit("a second entry")
    with pytest.raises(lock.LockError, match="criterion 3"):
        lock.add(repo.root, "accuracy.3")  # a new protocol lock is checked


def test_broken_no_single_primary_of_the_subject_is_seen_for_time_and_memory_too(
    tmp_path, capsys
):
    root = scoring_project(tmp_path)
    bench = root / "harness/bench.toml"
    bench.write_text(bench.read_text("utf-8") + SECOND_DATASET, encoding="utf-8")
    assert declare.load(root).problems == ()
    code, lines = check(root, capsys)
    said = "no single primary of the subject to compare with other-2"
    assert [n for n in lines if "criterion" in n] == [
        f"warning: analysis accuracy: criterion {n} ({measure}): {said}"
        for n, measure in (
            (1, "conflicts"),
            (2, "exact"),
            (3, "pair-conflicts"),
            (4, "pair-conflicts"),
            (6, "peak_mb"),
        )
    ]


@pytest.mark.parametrize(
    "base", ["project", "schema32", "score-project", "score-self", "score-thinned"]
)
def test_the_passing_projects_have_no_such_criterion(tmp_path, capsys, base):
    """score-self and score-thinned reach their truth through config_pairs, not
    through a dataset."""
    _, lines = check(scoring_project(tmp_path, base=base), capsys)
    assert not [n for n in lines if "criterion" in n]


def test_the_check_and_the_verdict_pair_configs_with_one_function():
    from harnesskit import criteria

    assert criteria.pairing.sides is pairing.sides


def edited(root, change):
    bench = root / "harness/bench.toml"
    text = bench.read_text("utf-8")
    new = change(text)
    assert new != text
    bench.write_text(new, encoding="utf-8")
    return root


def test_broken_a_config_whose_input_is_a_placeholder_does_not_stop_the_check(
    tmp_path, capsys
):
    """Found in review: the pairing looked the input up and raised."""
    old = 'tool = "other"\ninput = "cohort-called"'
    root = edited(
        scoring_project(tmp_path),
        lambda text: text.replace(old, 'tool = "other"\ninput = "TODO: which file"'),
    )
    code, lines = check(root, capsys)
    assert code == 1
    assert lines[-2:] == [
        '  config other: input = "TODO: which file"',
        "bench check: 1 placeholders, 0 problems",
    ]


def test_broken_a_subject_with_no_other_tool_to_compare_with(tmp_path, capsys):
    def without_other(text):
        tables = re.split(r"(?m)^(?=\[)", text)
        return "".join(
            t for t in tables if not (t.startswith("[[config]]") and 'id = "other"' in t)
        )

    root = edited(scoring_project(tmp_path), without_other)
    code, lines = check(root, capsys)
    said = "no other tool has a primary config to compare with"
    assert [n for n in lines if "criterion" in n] == [
        f"warning: analysis accuracy: criterion {n} ({measure}): {said}"
        for n, measure in (
            (1, "conflicts"),
            (2, "exact"),
            (3, "pair-conflicts"),
            (4, "pair-conflicts"),
            (6, "peak_mb"),
        )
    ]


def test_broken_an_analysis_that_scores_nothing_cannot_judge_a_count(tmp_path, capsys):
    root = edited(
        scoring_project(tmp_path),
        lambda text: text.replace('scoring_trees = ["pt", "alt"]\n', ""),
    )
    _, lines = check(root, capsys)
    said = "the analysis has no scoring_trees, so nothing is scored"
    assert [n for n in lines if "criterion" in n] == [
        f"warning: analysis accuracy: criterion {n} ({measure}): {said}"
        for n, measure in (
            (1, "conflicts"),
            (2, "exact"),
            (2, "detail"),
            (3, "pair-conflicts"),
            (4, "pair-conflicts"),
        )
    ]


def test_broken_a_guard_no_truth_yields_is_named(tmp_path, capsys):
    guarded = (
        '[[analysis.accuracy.criterion]]\nmeasure = "exact"\n'
        'compare = "subject-vs-each"\nrule = "not-worse"\n'
        'guard = ["pair-conflicts"]\n\n\n[[tree]]\nid = "pt"'
    )
    root = edited(
        scoring_project(tmp_path, "criterion-no-declared-truth"),
        lambda text: text.replace('\n[[tree]]\nid = "pt"', guarded),
    )
    _, lines = check(root, capsys)
    assert f"warning: analysis accuracy: {PAIRS.format(7, 'declared ')}" in lines


def namespace_bench(criterion):
    """Two reduced configs of one tool, each paired with the same full one, and
    one self-consistency truth: only the reduced configs are scored on it."""
    configs = tuple(
        SimpleNamespace(
            id=name, tool="subject", input="in", tree="pt", primary=True,
            analysis=("a",), variant="",
        )
        for name in ("thin-1", "thin-2", "full")
    )
    bench = SimpleNamespace(
        tools=(SimpleNamespace(id="subject", status="run"),),
        configs=configs,
        inputs=(SimpleNamespace(id="in", dataset="cohort"),),
        subject=SimpleNamespace(id="subject"),
    )
    analysis = SimpleNamespace(id="a", criterion=(criterion,), scoring_trees=("pt",))
    own = SimpleNamespace(
        id="own",
        kind="self-consistency",
        config_pairs=(("thin-1", "full"), ("thin-2", "full")),
    )
    return bench, analysis, [(own, "")]


def between(a, b):
    return SimpleNamespace(
        measure="pair-conflicts", compare="config-vs-config", a=a, b=b, guard=()
    )


def test_a_self_consistency_truth_is_scored_for_the_reduced_config_of_each_pair():
    assert pairing.unevaluable(*namespace_bench(between("thin-1", "thin-2"))) == []


def test_broken_the_full_config_of_a_pair_has_no_cell_of_its_own():
    (found,) = pairing.unevaluable(*namespace_bench(between("thin-1", "full")))
    assert found.endswith("no truth yields this for both thin-1 and full")


def test_the_terminal_names_the_verdict_against_each_of_several_rivals():
    found = {
        "criterion": 1,
        "measure": "conflicts",
        "verdict": "cannot be evaluated",
        "by_competitor": [
            {"b": "rival", "verdict": "met"},
            {"b": "unplaced", "verdict": "cannot be evaluated"},
        ],
    }
    assert list(cli.verdict_lines(found)) == [
        "criterion 1 (conflicts): cannot be evaluated",
        "  against rival: met",
        "  against unplaced: cannot be evaluated",
    ]
    found["by_competitor"] = found["by_competitor"][:1]
    assert list(cli.verdict_lines(found)) == ["criterion 1 (conflicts): cannot be evaluated"]


def whole(lines):
    return [(str(line), line.whole) for line in lines]


def test_a_criterion_is_whole_only_when_no_rival_could_be_met(tmp_path):
    """One rival that cannot be compared leaves the verdict against the others:
    a warning. A guard no truth yields stops every one: whole."""
    root = scoring_project(tmp_path)
    bench = root / "harness/bench.toml"
    bench.write_text(bench.read_text("utf-8") + SECOND_DATASET, encoding="utf-8")
    loaded = declare.load(root)
    (analysis,) = loaded.bench.analyses
    truths = pairing.declared_datasets(loaded.bench, loaded.truths)
    found = pairing.unevaluable(loaded.bench, analysis, truths)
    assert found and not any(line.whole for line in found)
    lab = [pair for pair in truths if pair[0].id == "lab"]
    partly = pairing.unevaluable(loaded.bench, analysis, lab)
    by_number = {str(line).split(" ")[1]: line.whole for line in partly}
    assert by_number == {"1": False, "2": False, "3": True, "4": True, "6": False}


def test_a_guard_no_truth_yields_makes_the_criterion_whole(tmp_path):
    guarded = (
        '[[analysis.accuracy.criterion]]\nmeasure = "exact"\n'
        'compare = "subject-vs-each"\nrule = "not-worse"\n'
        'guard = ["pair-conflicts"]\n\n\n[[tree]]\nid = "pt"'
    )
    root = edited(
        scoring_project(tmp_path, "criterion-no-declared-truth"),
        lambda text: text.replace('\n[[tree]]\nid = "pt"', guarded),
    )
    loaded = declare.load(root)
    (analysis,) = loaded.bench.analyses
    truths = pairing.declared_datasets(loaded.bench, loaded.truths)
    found = pairing.unevaluable(loaded.bench, analysis, truths)
    assert (PAIRS.format(7, ""), True) in whole(found)


def test_broken_lock_add_warns_where_only_some_rivals_can_be_compared(
    tmp_path, committed, capsys
):
    root = scoring_project(tmp_path)
    bench = root / "harness/bench.toml"
    bench.write_text(bench.read_text("utf-8") + SECOND_DATASET, encoding="utf-8")
    repo = committed(root)
    assert cli.main(["lock", "add", "accuracy", "--root", str(repo.root)]) == 0
    out = capsys.readouterr().out
    said = (
        "warning: criterion 1 (conflicts): no single primary of the subject to "
        "compare with other-2: the criterion as a whole can never be met; the "
        "export gives the verdict against each other tool"
    )
    assert said in out.splitlines()
    assert (repo.root / "harness/locks/accuracy.json").is_file()
