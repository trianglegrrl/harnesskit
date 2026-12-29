import pytest

from harnesskit import relate
from harnesskit.relate import Relation

# R -> H -> H1 -> H1a, and R -> U
TREE = {"H": "R", "H1": "H", "H1a": "H1", "U": "R"}


@pytest.mark.parametrize(
    "call, expected",
    [
        ("H1", Relation.EXACT),
        ("H1a", Relation.DEEPER),
        ("H", Relation.SHALLOWER),
        ("R", Relation.SHALLOWER),
        ("U", Relation.CONFLICT),
        (None, Relation.NO_CALL),
        ("Z9", Relation.UNPLACEABLE),
    ],
)
def test_against_truth(call, expected):
    assert relate.to_truth(call, "H1", TREE) is expected


@pytest.mark.parametrize(
    "first, second, expected",
    [
        ("H1", "H1", Relation.SAME),
        ("H", "H1a", Relation.ABOVE),
        ("H1a", "H", Relation.BELOW),
        ("H1a", "U", Relation.CONFLICT),
        (None, "U", Relation.NO_CALL),
        ("U", None, Relation.NO_CALL),
        ("Z9", "U", Relation.UNPLACEABLE),
        ("Z9", "Z9", Relation.UNPLACEABLE),
    ],
)
def test_pair(first, second, expected):
    assert relate.pair(first, second, TREE) is expected


def test_truth_outside_the_tree_is_an_error():
    with pytest.raises(relate.RelateError, match="truth node 'Z9'"):
        relate.to_truth("H1", "Z9", TREE)


def test_a_cycle_is_an_error():
    with pytest.raises(relate.RelateError, match="cycle"):
        relate.to_truth("a", "c", {"a": "b", "b": "a", "c": "a"})


def test_inputs_are_not_changed():
    before = dict(TREE)
    relate.to_truth("H1a", "H1", TREE)
    assert TREE == before
