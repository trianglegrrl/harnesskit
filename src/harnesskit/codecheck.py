"""Import declared parsers and mappings before anything is run, so that one that
cannot be imported is found then and not at the export. This runs them."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from harnesskit import declare
from harnesskit.declare_model import Analysis, Bench


def import_each(root: Path, named: Iterable[str]) -> None:
    """Import the module of each `module:function`, one context for each."""
    for function in dict.fromkeys(named):
        if ":" in function:
            with declare.importing_from(root):
                declare.import_function(*function.split(":", 1))


def used(bench: Bench, analysis: Analysis) -> list[str]:
    """The parsers and mappings an analysis will import."""
    tools = {c.tool for c in bench.configs if analysis.id in c.analysis}
    parsers = [t.parser for t in bench.tools if t.id in tools and t.status == "run"]
    trees = [t for t in bench.trees if t.id in analysis.scoring_trees]
    return parsers + [tree.mapping for tree in trees]


def _problems(root: Path, named: Iterable[tuple[str, str]]) -> list[str]:
    found = []
    for where, function in named:
        if ":" not in function:  # reported by the static checks
            continue
        if reason := declare.import_problem(root, function):
            found.append(f"{where}: cannot import {function}: {reason}")
    return found


def failures(root: Path, bench: Bench, analysis: Analysis) -> list[str]:
    """What stops an analysis's parsers and mappings importing."""
    wanted = set(used(bench, analysis))
    named = declare.named_functions(bench)
    return _problems(root, [(w, f) for w, f in named if f in wanted])


def bench_problems(root: Path, loaded: declare.Declarations) -> list[str]:
    """What stops any declared parser or mapping importing."""
    return _problems(root.resolve(), declare.named_functions(loaded.bench))
