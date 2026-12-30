"""What an export says beside its figures and comparisons."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from harnesskit import score


def trees(root: Path, context: score.Context) -> Iterator[dict]:
    """The adapted trees, with what is declared to differ, and each tree built
    into a tool that is declared as adapted from none."""
    used = {c.tree for c in context.configs} | set(context.analysis.scoring_trees)
    for tree in context.loaded.bench.trees:
        if tree.id in used and tree.built_in and not tree.adapted_from:
            yield {
                "tree": tree.id,
                "adapted_from": "",
                "differences": "",
                "differences_unknown": "",
                "built_in": True,
            }
        elif tree.id in used and tree.adapted_from:
            differences = ""
            if tree.differences:
                differences = (root / tree.differences).read_text(encoding="utf-8")
            yield {
                "tree": tree.id,
                "adapted_from": tree.adapted_from,
                "differences": differences,
                "differences_unknown": tree.differences_unknown,
            }


def cannot_read(context: score.Context) -> list[dict]:
    """Recorded apart from the figures, and from failures."""
    return [
        {
            "config": c.id,
            "tool": c.tool,
            "input": c.input,
            "reason": context.runs(c.id)[0].record["reason"],
        }
        for c in context.unreadable
    ]


def not_run(context: score.Context) -> list[str]:
    """Tools declared run that no config of this analysis names: they are in no
    table and no comparison, which the export has to say."""
    analysis = context.analysis.id
    named = {c.tool for c in context.loaded.bench.configs if analysis in c.analysis}
    tools = context.loaded.bench.tools
    return [t.id for t in tools if t.status == "run" and t.id not in named]
