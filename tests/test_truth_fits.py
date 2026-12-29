"""Every sample a truth names is in the dataset it is compared on."""

import os
import shutil

import pytest
from conftest import TESTS, Repo

from harnesskit import declare, lock, score, truthsets


@pytest.fixture
def locking(tmp_path, monkeypatch):
    """`lock add` on the scoring project with these folders laid over it."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    def add(*folders: str):
        root = tmp_path / "project"
        for folder in ("ok/score-project", *folders):
            shutil.copytree(TESTS / folder, root, dirs_exist_ok=True)
        Repo(root, tmp_path / "remote.git").commit("project")
        return lock.add(root, "accuracy")

    return add


@pytest.mark.parametrize(
    "folder, message",
    [
        ("truth-sample-of-another-dataset", "truth lab: sample T1 is not in dataset cohort"),
        ("truth-no-config-uses", "truth lab-c: no config of accuracy uses it"),
    ],
)
def test_broken_truth_stops_lock_add(locking, folder, message):
    with pytest.raises(lock.LockError, match=message):
        locking(f"broken/{folder}")


def test_broken_half_present_self_consistency_pair_stops_lock_add(locking):
    message = "truth own: subject-full is not a config of accuracy"
    with pytest.raises(lock.LockError, match=message):
        locking("ok/score-self", "broken/self-consistency-half-present")


def test_ok_truths_fit_their_datasets(locking):
    assert locking("ok/score-self").is_file()


@pytest.mark.parametrize(
    "file, side", [("data/pairs.tsv", "S1\tT9\n"), ("data/pairs.tsv", "T9\tS1\n")]
)
def test_broken_either_side_of_a_pair_is_checked(tmp_path, file, side):
    """Scoring calls the same function as `lock add`."""
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "score-project", root)
    (root / file).write_text(side, encoding="utf-8")
    loaded = declare.load(root)
    with pytest.raises(truthsets.TruthError, match="sample T9 is not in dataset cohort"):
        truthsets.named_by_log(root, "accuracy", loaded.bench, loaded.truths, [1])


@pytest.mark.parametrize(
    "pair, message",
    [
        ("S7\tS1\n", "sample S7 is not in dataset cohort-thin"),  # the reduced side
        ("S1\tS9\n", "sample S9 is not in dataset cohort;"),  # the full side
    ],
)
def test_broken_each_side_of_self_consistency_has_its_dataset(
    locking, tmp_path, pair, message
):
    (tmp_path / "over/data").mkdir(parents=True)
    (tmp_path / "over/data/self.tsv").write_text(pair, encoding="utf-8")
    with pytest.raises(lock.LockError, match=message):
        locking("ok/score-thinned", tmp_path / "over")


def declared(tmp_path, *folders):
    root = tmp_path / "project"
    for folder in ("ok/score-project", *folders):
        shutil.copytree(TESTS / folder, root, dirs_exist_ok=True)
    return root


def test_broken_a_reduced_config_in_two_pairs_of_one_truth(tmp_path):
    """A criterion matches cells by truth and tree, not by the full config."""
    root = declared(tmp_path, "ok/score-thinned", "broken/self-consistency-reduced-twice")
    assert declare.check(root) == ["truth own: 'subject-thin' is the reduced config of two pairs"]


def test_ok_two_reduced_configs_may_share_a_full_one(tmp_path):
    root = declared(tmp_path, "ok/score-thinned")
    truth = root / "harness/truth.toml"
    one = '["subject-thin", "subject"]'
    two = one + ', ["subject-2threads", "subject"]'
    truth.write_text(truth.read_text("utf-8").replace(one, two), encoding="utf-8")
    assert declare.check(root) == []


UNSCORABLE = [
    ("scoring-no-canary-floor", "the analysis declares no canary_conflict_floor"),
    ("scoring-no-truth-named", "no truth is named in the method log for accuracy"),
]


@pytest.mark.parametrize("folder, message", UNSCORABLE)
def test_broken_analysis_that_could_not_be_scored_stops_lock_add(
    locking, folder, message
):
    with pytest.raises(lock.LockError, match=message):
        locking(f"broken/{folder}")


@pytest.mark.parametrize("folder, message", UNSCORABLE)
def test_scoring_still_refuses_what_lock_add_let_through(
    benched, monkeypatch, folder, message
):
    """A lock made before `lock add` checked this: scoring stays the backstop."""
    monkeypatch.setattr(lock, "_check_scorable", lambda *args: None, raising=False)
    repo, results = benched(folder)
    with pytest.raises(score.ScoreError, match=message):
        score.score(repo.root, "accuracy", results)


REMEDY = "give that dataset its own file or remove the row"


@pytest.mark.parametrize(
    "folder, said",
    [
        (
            "truth-sample-of-another-dataset",
            "sample T1 is not in dataset cohort; it is in data/truth.tsv, column 1",
        ),
    ],
)
def test_broken_the_refusal_names_the_file_and_the_remedy(locking, folder, said):
    with pytest.raises(lock.LockError, match=f"{said}: {REMEDY}$"):
        locking(f"broken/{folder}")


def test_broken_the_refusal_names_the_pairs_column(tmp_path):
    root = declared(tmp_path)
    (root / "data/pairs.tsv").write_text("S1\tT9\n", encoding="utf-8")
    loaded = declare.load(root)
    said = f"sample T9 is not in dataset cohort; it is in data/pairs.tsv, column 2: {REMEDY}"
    with pytest.raises(truthsets.TruthError, match=said):
        truthsets.named_by_log(root, "accuracy", loaded.bench, loaded.truths, [1])


SWAP = (
    "truth own: config pair ['subject', 'subject-thin'] is [full, reduced]: "
    "cohort-thin is derived from cohort; swap the two"
)


def rewritten(root, old, new):
    path = root / "harness/bench.toml"
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_broken_a_backwards_config_pair(tmp_path):
    root = declared(tmp_path, "ok/score-thinned", "broken/self-consistency-pair-backwards")
    assert declare.check(root) == [SWAP]


def test_broken_a_backwards_config_pair_stops_lock_add(locking):
    with pytest.raises(lock.LockError, match="swap the two"):
        locking("ok/score-thinned", "broken/self-consistency-pair-backwards")


def test_broken_a_backwards_pair_two_steps_down(tmp_path):
    root = declared(tmp_path, "ok/score-thinned", "broken/self-consistency-pair-backwards")
    path = root / "harness/bench.toml"
    text = path.read_text(encoding="utf-8")
    thin = text[text.index('[[dataset]]\nid = "cohort-thin"') : text.index('[[input]]\nid = "thin-raw"')]
    mid = thin.replace('id = "cohort-thin"', 'id = "cohort-mid"')
    rewritten(root, thin, mid + thin.replace('derived_from = "cohort"', 'derived_from = "cohort-mid"'))
    assert declare.check(root) == [SWAP]


def test_ok_a_config_pair_the_right_way_round(tmp_path):
    assert declare.check(declared(tmp_path, "ok/score-thinned")) == []


def test_ok_datasets_with_no_derivation_cannot_be_checked(tmp_path):
    """Either order is accepted: nothing says which dataset is the reduced one."""
    root = declared(tmp_path, "ok/score-thinned", "broken/self-consistency-pair-backwards")
    rewritten(
        root,
        'derived_from = "cohort"\nmade_by = ["samtools", "view", "-s", "{seed}.{fraction}"]\n'
        "depths = [0.5]\nseeds = [1]\n",
        "",
    )
    assert declare.check(root) == []
