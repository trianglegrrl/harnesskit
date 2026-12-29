"""The relation of each call, one cell per configuration, truth and tree."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from harnesskit import artefacts, declare, parsed, relate
from harnesskit.declare_model import Tree

NOT_COMPARED = ("no call", "unplaceable", "failed")
_ABSENT = "\0not in the tree"


class CellError(Exception):
    """A mapping or a truth does not fit the results."""


@dataclass(frozen=True)
class Placed:
    """A scoring tree with the project's way of placing a name on it."""

    tree: str
    parent: Mapping[str, str]
    node_of: Callable[[str], str | None]
    detail_of: Callable[[str], float] | None

    def known(self, node: str | None) -> bool:
        return node is not None and (node in self.parent or node in self.roots)

    @property
    def roots(self) -> set[str]:
        return set(self.parent.values()) - set(self.parent)

    def depth(self, node: str) -> int:
        steps = 0
        while node in self.parent and steps <= len(self.parent):
            node, steps = self.parent[node], steps + 1
        return steps


@dataclass(frozen=True)
class Unit:
    relation: str
    depth: float | None = None
    alternative: float | None = None


def place(root: Path, tree: Tree) -> Placed:
    """Call inside declare.importing_from(root)."""
    if problems := artefacts.problems(root, tree.artefact):
        raise CellError(f"tree {tree.id}: {problems[0]}")
    module, _, function = tree.mapping.partition(":")
    try:
        found = declare.import_function(module, function)(root / tree.artefact.path)
        parent, node_of, *rest = found
    except Exception as error:  # project code may raise anything
        raise CellError(f"mapping {tree.mapping} failed: {error}") from None
    return Placed(tree.id, dict(parent), node_of, rest[0] if rest else None)


def _node(placed: Placed, row: parsed.Row) -> str | None:
    """The node of a call; None for no call, a marker when it cannot be placed."""
    if row.status != "call":
        return None
    node = placed.node_of(row.call)
    return node if placed.known(node) else _ABSENT


def _unit(placed: Placed, relation: str, nodes: list[str]) -> Unit:
    """A relation and the detail reached by the calls that have a node."""
    known = [n for n in nodes if placed.known(n)]
    if not known:
        return Unit(relation)
    depth = sum(map(placed.depth, known)) / len(known)
    other = None
    if placed.detail_of:
        other = sum(map(placed.detail_of, known)) / len(known)
    return Unit(relation, depth, other)


def _row(rows: Mapping[str, parsed.Row], sample: str) -> parsed.Row:
    """A run that failed outright has no rows: its samples failed."""
    return rows.get(sample) or parsed.Row(sample, "failed", None)


def against_truth(
    placed: Placed, rows: Mapping[str, parsed.Row], labels: Mapping[str, str]
) -> tuple[dict[str, Unit], int]:
    """Units by sample, and how many truth labels the tree cannot place."""
    units, unplaced = {}, 0
    for sample, label in labels.items():
        truth = placed.node_of(label)
        if not placed.known(truth):
            unplaced += 1
            continue
        row = _row(rows, sample)
        if row.status == "failed":
            units[sample] = Unit("failed")
            continue
        node = _node(placed, row)
        relation = relate.to_truth(node, truth, placed.parent).value
        units[sample] = _unit(placed, relation, [node])
    return units, unplaced


def between(
    placed: Placed,
    first: Mapping[str, parsed.Row],
    second: Mapping[str, parsed.Row],
    pairs: tuple[tuple[str, str], ...],
) -> dict[str, Unit]:
    """Units by pair: the first side's call of one against the other's."""
    units = {}
    for one, two in pairs:
        rows = _row(first, one), _row(second, two)
        if any(row.status == "failed" for row in rows):
            units[f"{one}+{two}"] = Unit("failed")
            continue
        nodes = [_node(placed, row) for row in rows]
        relation = relate.pair(*nodes, placed.parent).value
        units[f"{one}+{two}"] = _unit(placed, relation, nodes)
    return units


def _turned(values: list) -> list:
    """A sorted list turned by half: no value stays where an equal one was,
    unless one value is more than half of them."""
    half = len(values) // 2
    return values[half:] + values[:half]


def shuffled_labels(labels: Mapping[str, str]) -> dict[str, str]:
    """Each sample given another's label, for the canary. Sorting by label
    first changes as many as any shuffle can, whatever the file's order."""
    samples = sorted(labels, key=lambda sample: (labels[sample], sample))
    return dict(zip(samples, _turned([labels[s] for s in samples])))


def shuffled_pairs(
    pairs: tuple[tuple[str, str], ...], call_of: Callable[[str], str | None]
) -> tuple[tuple[str, str], ...]:
    """Each sample given another's partner: as above, by the partner's call."""
    ordered = sorted(pairs, key=lambda p: (call_of(p[1]) or "", p[1], p[0]))
    partners = _turned([two for _, two in ordered])
    return tuple((one, two) for (one, _), two in zip(ordered, partners))
