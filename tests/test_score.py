"""Scoring (SPEC section 5). Truth: H1a H1 H2 J1 J H1a H2 J1 for S1..S8.

subject calls  H1a H1 H2 J1 J H1 H2 H2 : exact S1-S5, S7; shallower S6; conflict S8
other calls    H2 H1a J H J1 J "" X9   : conflict S1 S3 S4 S6; deeper S2 S5;
                                         no call S7; unplaceable S8
Depths below the root: H 1, H1 2, H1a 3, H2 2, J 1, J1 2.
"""

import shutil

import pytest
from conftest import TESTS

from harnesskit import canary, cells, cli, export, results, score


def row(report, config, truth, tree, repetition=1):
    (found,) = [
        r
        for r in report["rows"]
        if (r["config"], r["truth"], r["tree"], r["repetition"])
        == (config, truth, tree, repetition)
    ]
    return found


def counts(found):
    return {k: v for k, v in found["counts"].items() if v}


@pytest.fixture
def report(benched):
    repo, results = benched()
    return score.score(repo.root, "accuracy", results).report()


def test_against_truth_on_the_first_tree(report):
    subject = row(report, "subject", "lab", "pt")
    assert subject["n"] == 8
    assert counts(subject) == {"exact": 6, "shallower": 1, "conflict": 1}
    # 3 + 2 + 2 + 2 + 1 + 2 + 2 + 2 = 16 over 8 placed calls
    assert subject["detail"] == 2.0
    other = row(report, "other", "lab", "pt")
    assert counts(other) == {
        "conflict": 4,
        "deeper": 2,
        "no call": 1,
        "unplaceable": 1,
    }
    assert other["detail"] == pytest.approx((2 + 3 + 1 + 1 + 2 + 1) / 6)


def test_pairs(report):
    # (S1,S2) (S3,S7) (S4,S8) (S5,S6)
    subject = row(report, "subject", "relatives", "pt")
    assert counts(subject) == {"below": 1, "same": 1, "conflict": 2}
    other = row(report, "other", "relatives", "pt")
    assert counts(other) == {"conflict": 1, "no call": 1, "unplaceable": 1, "below": 1}


def test_both_trees_and_how_many_calls_change_between_them(report):
    # On "alt" H2 is under H1 and J1 under H: S4 and S5 of "other" change.
    assert counts(row(report, "other", "lab", "alt")) == {
        "shallower": 1,
        "conflict": 4,
        "deeper": 1,
        "no call": 1,
        "unplaceable": 1,
    }
    changed = {
        (c["config"], c["truth"]): c["changed"]
        for c in report["relation_changes"]
        if c["repetition"] == 1
    }
    assert changed[("other", "lab")] == 2


def test_every_repetition_is_scored_and_disagreement_reported(report):
    assert row(report, "subject", "lab", "pt", 2)["counts"]["exact"] == 6
    assert report["disagreement"] == {"subject": 0, "subject-2threads": 0, "other": 0}


def test_what_a_source_may_be_reported_as(report):
    kinds = {t["id"]: t["reported_as"] for t in report["truths"]}
    assert kinds == {"lab": "accuracy", "relatives": "error detection"}


def test_broken_parser_that_tolerates_truncation_stops_scoring(benched):
    repo, results = benched("score-tolerant-parser")
    with pytest.raises(score.ScoreError, match="truncated output .* still parses"):
        score.score(repo.root, "accuracy", results)


def test_broken_mapping_that_hides_shuffled_labels_stops_scoring(benched):
    repo, results = benched("score-root-mapping")
    with pytest.raises(score.ScoreError, match="shuffled .* conflict share 0.00"):
        score.score(repo.root, "accuracy", results)


def test_pilot_results_are_not_scored(benched):
    repo, results = benched(pilot=True)
    with pytest.raises(score.ScoreError, match="pilot"):
        score.score(repo.root, "accuracy", results)


def test_a_changed_mapping_is_not_imported(benched, tmp_path):
    repo, results = benched()
    marker = tmp_path / "imported"
    mapping = repo.root / "mapping.py"
    mapping.write_text(
        mapping.read_text(encoding="utf-8") + f"\nopen({str(marker)!r}, 'w').close()\n",
        encoding="utf-8",
    )
    with pytest.raises(score.ScoreError, match="protocol differs.*mapping.py"):
        score.score(repo.root, "accuracy", results)
    assert not marker.exists()


def test_edited_calls_are_not_scored(benched):
    repo, results = benched()
    calls = results / "runs/001-subject-r1/calls.tsv"
    calls.write_text(calls.read_text(encoding="utf-8").replace("H1a", "H1"), encoding="utf-8")
    with pytest.raises(score.ScoreError, match="calls.tsv .* changed"):
        score.score(repo.root, "accuracy", results)


def test_cli_prints_the_counts_and_refuses_a_pilot(benched, capsys):
    repo, results = benched()
    args = ["bench", "score", "accuracy", "--root", str(repo.root), "--results"]
    assert cli.main([*args, str(results)]) == 0
    out = capsys.readouterr().out
    assert "subject lab pt r1: n=8 exact=6 shallower=1 conflict=1 detail=2.00" in out
    assert cli.main([*args, str(results / "nowhere")]) == 2


def test_self_consistency_compares_a_tool_with_its_own_full_call(benched):
    lay = lambda root: shutil.copytree(TESTS / "ok" / "score-self", root, dirs_exist_ok=True)
    repo, results = benched(prepare=lay)
    report = score.score(repo.root, "accuracy", results).report()
    own = row(report, "subject-2threads", "own", "pt")
    assert own["against"] == "subject" and counts(own) == {"same": 8}
    assert own["detail"] == 2.0
    assert [r for r in report["rows"] if r["truth"] == "own" and r["tool"] == "other"] == []


def laid(*names):
    def lay(root):
        for folder in (TESTS / "ok/score-self", *(TESTS / "broken" / n for n in names)):
            shutil.copytree(folder, root, dirs_exist_ok=True)

    return lay


def test_broken_self_consistency_of_a_secondary_config_has_its_canary(benched):
    repo, results = benched(prepare=laid("score-self-blind"))
    with pytest.raises(score.ScoreError, match="shuffled pair partners of own"):
        score.score(repo.root, "accuracy", results)


def test_broken_export_of_a_truth_that_no_canary_tried(benched, monkeypatch):
    repo, results = benched()
    monkeypatch.setattr(score, "_shuffle_canary", lambda *args: False)
    with pytest.raises(export.ExportError, match="no shuffle canary.*lab on alt"):
        export.export(repo.root, "accuracy", results)


def a_run(tmp_path, files):
    for rel, text in files.items():
        (tmp_path / "out" / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "out" / rel).write_text(text, encoding="utf-8")
    return results.RunResult("001-x-r1", {}, {}, tmp_path / "out")


def test_the_truncation_canary_on_a_directory_output(tmp_path):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    run = a_run(tmp_path, {"output/a.tsv": "S1\tH\n", "output/b.tsv": "S2\tJ\n"})
    canary.truncated_output(root, "project_bench:parse", run, ("S1", "S2"))
    tolerant = "def parse(path):\n    return [(s, 'no-call', None) for s in ('S1', 'S2')]\n"
    (root / "project_bench.py").write_text(tolerant, encoding="utf-8")
    with pytest.raises(canary.CanaryError, match="still parses"):
        canary.truncated_output(root, "project_bench:parse", run, ("S1", "S2"))
    assert (tmp_path / "out/output/a.tsv").read_text(encoding="utf-8").endswith("\n")


@pytest.mark.parametrize("files", [{"samples/S1": "S1\tH\n"}, {"samples/S1/c.tsv": "S1\tH\n"}])
def test_per_sample_output_removed_must_surface_as_failed(tmp_path, files):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "run-project", root)
    run = a_run(tmp_path, files)
    canary.truncated_output(root, "project_bench:parse", run, ("S1",))
    for rows, passes in [("[('S1', 'failed', None)]", True), ("[]", True),
                         ("[('S1', 'no-call', None)]", False),
                         ("[('S1', 'call', 'H')]", False)]:
        source = f"def parse(path):\n    return {rows}\n"
        (root / "project_bench.py").write_text(source, encoding="utf-8")
        if passes:
            canary.truncated_output(root, "project_bench:parse", run, ("S1",))
            continue
        with pytest.raises(canary.CanaryError, match="removed output"):
            canary.truncated_output(root, "project_bench:parse", run, ("S1",))
    assert (tmp_path / "out" / next(iter(files))).is_file()


def test_broken_a_truth_listed_in_the_same_order_twice_is_not_refused(benched):
    """The labels repeat after half the list, so turning the list by half changed
    none of them and the canary refused a sound result."""
    repo, results = benched("truth-repeats-the-people-in-order")
    assert score.scored(repo.root, score.checked(repo.root, "accuracy", results))


def test_a_shuffle_does_not_depend_on_the_order_of_the_rows():
    labels = {"a": "H1", "b": "H2", "c": "H1", "d": "H2"}
    moved = cells.shuffled_labels(labels)
    assert moved == cells.shuffled_labels(dict(reversed(labels.items())))
    assert all(moved[sample] != label for sample, label in labels.items())


def test_broken_a_shuffle_gives_every_sample_a_partner_called_otherwise():
    """Two depths of the same two people, each paired with its own full run."""
    calls = {"f1": "H1", "f2": "H2"}
    pairs = (("x1", "f1"), ("x2", "f2"), ("y1", "f1"), ("y2", "f2"))
    moved = cells.shuffled_pairs(pairs, calls.get)
    assert sorted(one for one, _ in moved) == ["x1", "x2", "y1", "y2"]
    before = dict(pairs)
    assert all(calls[two] != calls[before[one]] for one, two in moved)


@pytest.mark.parametrize("named", ["cohort-thin", "cohort"])
def test_self_consistency_across_a_dataset_and_its_reduced_copy(benched, named):
    """The pair names its two configs, so the truth's dataset selects neither."""

    def lay(root):
        shutil.copytree(TESTS / "ok" / "score-thinned", root, dirs_exist_ok=True)
        truth = root / "harness/truth.toml"
        text = truth.read_text(encoding="utf-8")
        text = text.replace('dataset = "cohort-thin"', f'dataset = "{named}"')
        truth.write_text(text, encoding="utf-8")

    repo, results = benched(prepare=lay)
    report = score.score(repo.root, "accuracy", results).report()
    own = row(report, "subject-thin", "own", "pt")
    assert own["against"] == "subject" and counts(own) == {"same": 6}
    assert {r["config"] for r in report["rows"] if r["truth"] == "own"} == {"subject-thin"}
    assert export.export(repo.root, "accuracy", results)["main"]["accuracy"]
