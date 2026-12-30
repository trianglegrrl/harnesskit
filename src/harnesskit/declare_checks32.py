"""Cross-checks of the tables draft 3.2 added."""

from __future__ import annotations

from collections.abc import Iterator

from harnesskit.declare_model import Bench, Input, Truth

AS_PUBLISHED = "as published"


def source_chain(bench: Bench, item: Input) -> tuple[Input, ...] | None:
    """The inputs from the published one to this one; None when it loops."""
    inputs = {i.id: i for i in bench.inputs}
    chain = [item]
    while chain[0].from_input in inputs:
        earlier = inputs[chain[0].from_input]
        if earlier in chain:
            return None
        chain.insert(0, earlier)
    return tuple(chain)


def _conversions(bench: Bench) -> Iterator[str]:
    converters = {c.id for c in bench.converters}
    inputs = {i.id: i for i in bench.inputs}
    for item in bench.inputs:
        where = f"input {item.id}"
        if item.made_by in ("", AS_PUBLISHED):
            if item.from_input:
                yield f"{where}: 'from_input' needs a converter in 'made_by'"
            continue
        if item.made_by not in converters:
            yield f"{where}: converter '{item.made_by}' is not declared"
        source = inputs.get(item.from_input)
        if not item.from_input:
            yield f"{where}: 'from_input' is required"
        elif source is None:
            yield f"{where}: input '{item.from_input}' is not declared"
        elif source.dataset != item.dataset:
            yield f"{where}: 'from_input' is of another dataset"
        if source_chain(bench, item) is None:
            yield f"{where}: 'from_input' leads back to itself"


def _built_in_trees(bench: Bench) -> Iterator[str]:
    for tree in bench.trees:
        where = f"tree {tree.id}"
        stated = bool(tree.differences) + bool(tree.differences_unknown)
        if tree.built_in and tree.adapted_from:
            if stated != 1:
                yield f"{where}: needs 'differences' or 'differences_unknown'"
        elif tree.built_in:  # its own tree, derived from no declared one
            for key in ("differences", "differences_unknown"):
                if getattr(tree, key):
                    yield f"{where}: '{key}' needs 'adapted_from'"
        elif tree.differences_unknown:
            yield f"{where}: 'differences_unknown' is only for a built-in tree"


def _scoring(bench: Bench) -> Iterator[str]:
    trees = {t.id: t for t in bench.trees}
    for analysis in bench.analyses:
        for name in analysis.scoring_trees:
            if name in trees and not trees[name].mapping:
                yield f"tree {name}: a scoring tree needs 'mapping'"


def _criteria(bench: Bench) -> Iterator[str]:
    for analysis in bench.analyses:
        configs = {c.id for c in bench.configs if analysis.id in c.analysis}
        for number, rule in enumerate(analysis.criterion, start=1):
            for name in (rule.a, rule.b):
                if rule.compare == "config-vs-config" and name and name not in configs:
                    yield (
                        f"analysis {analysis.id}: criterion #{number}: config "
                        f"'{name}' is not a config of {analysis.id}"
                    )


def _datasets_of_configs(bench: Bench) -> dict[str, str]:
    of_input = {i.id: i.dataset for i in bench.inputs}
    return {c.id: of_input.get(c.input, "") for c in bench.configs}


def _derived_from(bench: Bench, dataset: str) -> list[str]:
    """The datasets `dataset` is made from, nearest first; stops at a cycle."""
    parents = {d.id: d.derived_from for d in bench.datasets}
    found: list[str] = []
    while (dataset := parents.get(dataset, "")) and dataset not in found:
        found.append(dataset)
    return found


def _backwards(bench: Bench, where: str, pair: tuple[str, str]) -> Iterator[str]:
    """A pair is [reduced, full]. Where neither config's dataset is derived from
    the other's, nothing says which is which."""
    of_config = _datasets_of_configs(bench)
    first, second = (of_config.get(name, "") for name in pair)
    if first != second and first in _derived_from(bench, second):
        yield (
            f"{where}: config pair {list(pair)} is [full, reduced]: {second} is "
            f"derived from {first}; swap the two"
        )


def _config_pairs(bench: Bench, truths: tuple[Truth, ...]) -> Iterator[str]:
    tools = {config.id: config.tool for config in bench.configs}
    for truth in truths:
        where = f"truth {truth.id}"
        # a criterion matches cells by truth and tree, not by the full config
        seen: set[str] = set()
        for reduced, full in truth.config_pairs:
            if reduced in seen:
                yield f"{where}: '{reduced}' is the reduced config of two pairs"
            seen.add(reduced)
            if unknown := [n for n in (reduced, full) if n not in tools]:
                yield f"{where}: config '{unknown[0]}' is not declared"
            elif reduced == full:
                yield f"{where}: a config pair needs two different configurations"
            elif tools[reduced] != tools[full]:
                yield f"{where}: '{reduced}' and '{full}' are of different tools"
            else:
                yield from _backwards(bench, where, (reduced, full))


def checks32(bench: Bench, truths: tuple[Truth, ...]) -> list[str]:
    found = [
        *_conversions(bench),
        *_built_in_trees(bench),
        *_scoring(bench),
        *_criteria(bench),
        *_config_pairs(bench, truths),
    ]
    return list(dict.fromkeys(found))
