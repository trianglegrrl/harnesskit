"""How a call relates to a truth node or to another call (SPEC section 5).

A tree is a parent map, child -> parent. Pure functions.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum


class RelateError(Exception):
    """The tree or the truth node is unusable."""


class Relation(Enum):
    EXACT = "exact"
    DEEPER = "deeper"
    SHALLOWER = "shallower"
    SAME = "same"
    ABOVE = "above"
    BELOW = "below"
    CONFLICT = "conflict"
    NO_CALL = "no call"
    UNPLACEABLE = "unplaceable"


def _in_tree(node: str, parent: Mapping[str, str]) -> bool:
    return node in parent or node in parent.values()


def _ancestors(node: str, parent: Mapping[str, str]) -> set[str]:
    seen = {node}
    current = node
    while current in parent:
        current = parent[current]
        if current in seen:
            raise RelateError(f"the parent map has a cycle at '{current}'")
        seen.add(current)
    return seen - {node}


def to_truth(call: str | None, truth: str, parent: Mapping[str, str]) -> Relation:
    """Where a call sits relative to the truth node; None is a no call."""
    if not _in_tree(truth, parent):
        raise RelateError(f"truth node '{truth}' is not in the tree")
    if call is None:
        return Relation.NO_CALL
    if not _in_tree(call, parent):
        return Relation.UNPLACEABLE
    if call == truth:
        return Relation.EXACT
    if truth in _ancestors(call, parent):
        return Relation.DEEPER
    if call in _ancestors(truth, parent):
        return Relation.SHALLOWER
    return Relation.CONFLICT


def pair(first: str | None, second: str | None, parent: Mapping[str, str]) -> Relation:
    """ABOVE means the first call is an ancestor of the second."""
    if first is None or second is None:
        return Relation.NO_CALL
    if not (_in_tree(first, parent) and _in_tree(second, parent)):
        return Relation.UNPLACEABLE
    if first == second:
        return Relation.SAME
    if first in _ancestors(second, parent):
        return Relation.ABOVE
    if second in _ancestors(first, parent):
        return Relation.BELOW
    return Relation.CONFLICT
