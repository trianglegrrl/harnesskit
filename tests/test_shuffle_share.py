"""The shuffled-label check says what it found when it passes (issue 9)."""

import pytest

from harnesskit import cli, export, score


@pytest.fixture
def made(benched):
    repo, results = benched()
    return repo, results


def test_the_report_holds_the_share_of_every_truth_and_tree(made):
    repo, results = made
    found = score.score(repo.root, "accuracy", results).report()["shuffle_check"]
    assert [(f["truth"], f["tree"]) for f in found] == [
        ("lab", "pt"),
        ("relatives", "pt"),
        ("lab", "alt"),
        ("relatives", "alt"),
    ]
    for entry in found:
        assert entry["floor"] == 0.2
        assert entry["shuffled"] in ("labels", "pair partners")
        assert 0 < entry["conflicts"] <= entry["compared"]
        assert entry["conflict_share"] == entry["conflicts"] / entry["compared"]
        assert entry["conflict_share"] > entry["floor"]


def test_the_share_is_over_the_units_that_could_be_placed(made):
    """Two primaries, 8 labelled samples each; the other tool leaves S7 without
    a call and S8 unplaceable, so 14 of 16 are compared."""
    repo, results = made
    found = score.score(repo.root, "accuracy", results).report()["shuffle_check"]
    assert found[0]["compared"] == 14


def test_score_prints_each_share(made, capsys):
    repo, results = made
    args = ["bench", "score", "accuracy", "--root", str(repo.root)]
    assert cli.main([*args, "--results", str(results)]) == 0
    out = capsys.readouterr().out
    report = score.score(repo.root, "accuracy", results).report()
    first = report["shuffle_check"][0]
    assert (
        f"shuffled labels of lab on pt: conflict share {first['conflict_share']:.2f} "
        f"({first['conflicts']} of {first['compared']} compared; floor 0.2)"
    ) in out.splitlines()
    assert out.count("shuffled ") == 4


def test_the_export_carries_the_shares(made):
    repo, results = made
    document = export.export(repo.root, "accuracy", results)
    report = score.score(repo.root, "accuracy", results).report()
    assert document["shuffle_check"] == report["shuffle_check"]
    assert len(document["shuffle_check"]) == 4
