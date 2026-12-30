"""Checks that relate one declaration to another, or to the disk."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

from harnesskit import hashing, ids
from harnesskit.declare_checks32 import checks32
from harnesskit.declare_commands import command_problems
from harnesskit.declare_model import Artefact, Bench, Config, Truth


def _kinds(bench: Bench, truths: tuple[Truth, ...]) -> dict:
    return {
        "tree": bench.trees,
        "tool": bench.tools,
        "converter": bench.converters,
        "dataset": bench.datasets,
        "input": bench.inputs,
        "config": bench.configs,
        "truth": truths,
    }


def _repeats(bench: Bench, truths: tuple[Truth, ...]) -> Iterator[str]:
    for label, items in _kinds(bench, truths).items():
        for name, count in Counter(item.id for item in items).items():
            if name and count > 1:
                yield f"{label} {name}: declared more than once"


def _case_twins(names: Iterable[str]) -> Iterator[str]:
    """Pairs that a disk ignoring case would give one file."""
    seen: dict[str, str] = {}
    for name in dict.fromkeys(names):
        first = seen.setdefault(name.casefold(), name)
        if first != name:
            yield (
                f"'{first}' and '{name}' differ only in case: where a disk ignores "
                "case they would share a file"
            )


def _file_names(bench: Bench, truths: tuple[Truth, ...]) -> Iterator[str]:
    """Every declared id can be part of a file name; an analysis names a lock."""
    for label, items in _kinds(bench, truths).items():
        for item in items:
            if item.id and (found := ids.problem(item.id)):
                yield f"{label} {item.id}: {found}"
    analyses = [a.id for a in bench.analyses]
    for label, items in _kinds(bench, truths).items():
        ids_of_kind = (item.id for item in items if item.id)
        yield from (f"{label} {found}" for found in _case_twins(ids_of_kind))
    yield from (f"analysis {found}" for found in _case_twins(analyses))
    for name in analyses:
        if found := ids.problem(name):
            yield f"analysis {name}: {found}"
        elif "." in name or name.startswith("_"):
            yield (
                f"analysis {name}: names its lock, <analysis>.<n>.json: it takes "
                "no '.' and starts with a letter or digit"
            )


def _sample_ids(root: Path, bench: Bench) -> Iterator[str]:
    """A per-sample tool's output and logs are named by the sample id."""
    for path in dict.fromkeys(d.samples for d in bench.datasets):
        if not path or not (root / path).is_file():
            continue
        try:
            names = ids.sample_ids(root / path)
        except UnicodeDecodeError:
            yield f"{path}: not readable text"
            continue
        if not names:
            yield f"{path}: lists no sample id"
        for name, count in Counter(names).items():
            if count > 1:
                yield f"{path}: '{name}' is listed more than once"
        yield from (f"{path}: {found}" for n in names if (found := ids.problem(n)))
        yield from (f"{path}: {found}" for found in _case_twins(names))


def _names(bench: Bench) -> Iterator[tuple[str, str, str]]:
    """Every (where, kind, name) that must name a declared thing."""
    for analysis in bench.analyses:
        for tree in analysis.scoring_trees:
            yield f"analysis {analysis.id}", "tree", tree
    for tree in bench.trees:
        yield f"tree {tree.id}", "tree", tree.adapted_from
    for dataset in bench.datasets:
        yield f"dataset {dataset.id}", "dataset", dataset.derived_from
    for item in bench.inputs:
        yield f"input {item.id}", "dataset", item.dataset
        for tool in item.tools:
            yield f"input {item.id}", "tool", tool
    for config in bench.configs:
        where = f"config {config.id}"
        for analysis in config.analysis:
            yield where, "analysis", analysis
        yield where, "tool", config.tool
        yield where, "input", config.input
        yield where, "tree", config.tree


def _references(bench: Bench) -> Iterator[str]:
    declared = {
        "analysis": {item.id for item in bench.analyses},
        "tree": {item.id for item in bench.trees},
        "tool": {item.id for item in bench.tools},
        "dataset": {item.id for item in bench.datasets},
        "input": {item.id for item in bench.inputs},
    }
    for where, kind, name in _names(bench):
        if name and name not in declared[kind]:
            yield f"{where}: {kind} '{name}' is not declared"
    tools = {item.id: item.tools for item in bench.inputs}
    for config in bench.configs:
        listed = tools.get(config.input)
        if listed is not None and config.tool and config.tool not in listed:
            yield (
                f"config {config.id}: tool '{config.tool}' is not in the tools "
                f"of input '{config.input}'"
            )


def _runnable(bench: Bench) -> Iterator[str]:
    """What is configured must be able to run."""
    tools = {tool.id: tool for tool in bench.tools}
    for config in bench.configs:
        tool = tools.get(config.tool)
        if tool and tool.status == "excluded":
            yield f"config {config.id}: tool '{config.tool}' is excluded"
    for item in bench.inputs:
        for name in item.tools:
            tool = tools.get(name)
            if tool and tool.invocation == "per-sample" and not item.sample_files:
                yield f"input {item.id}: needs sample_files for the per-sample tool {name}"


def _subject(bench: Bench) -> Iterator[str]:
    marked = sum(t.subject and t.status == "run" for t in bench.tools)
    if marked != 1:
        yield f"exactly one run tool needs subject = true; found {marked}"


def _primaries(bench: Bench) -> Iterator[str]:
    """One primary for each tool, input and analysis; on a further tree there
    may be one more, but never two on the same tree."""
    runs = {tool.id for tool in bench.tools if tool.status == "run"}
    groups: dict[tuple[str, str, str], list[Config]] = {}
    for config in bench.configs:
        if config.tool in runs:
            for analysis in config.analysis:
                key = (config.tool, config.input, analysis)
                groups[key] = [*groups.get(key, []), config]
    for (tool, source, analysis), configs in groups.items():
        primaries = Counter(c.tree for c in configs if c.primary)
        where = f"{tool} on {source}"
        if not primaries:
            yield f"{where} for {analysis}: 0 primary configs; one is needed"
        for tree, count in primaries.items():
            if count > 1:
                yield (
                    f"{where} on {tree} for {analysis}: {count} primary configs; "
                    "at most one"
                )


class NoLimit(str):
    """A config with no no-call limit: a problem an unscored run can do
    without, since that run is where the limit is chosen."""

    def __new__(cls, config: str, analysis: str) -> NoLimit:
        text = f"config {config}: no 'max_no_call' here or in analysis {analysis}"
        found = super().__new__(cls, text)
        found.config, found.analysis = config, analysis
        return found


def _limits(bench: Bench) -> Iterator[str]:
    """Every config has a no-call limit; an unset max_failed means none may fail."""
    defaults = {a.id: a.max_no_call for a in bench.analyses}
    for config in bench.configs:
        if config.max_no_call is not None:
            continue
        for name in config.analysis:
            if name in defaults and defaults[name] is None:
                yield NoLimit(config.id, name)


def _artefacts(bench: Bench) -> Iterator[tuple[str, Artefact]]:
    """Every declared artefact and resource, with the table that declares it."""
    groups = [("tool", bench.tools), ("tree", bench.trees)]
    for label, owners in [*groups, ("converter", bench.converters)]:
        for owner in owners:
            if owner.artefact:
                yield f"{label} {owner.id}", owner.artefact
            for resource in owner.resources:
                yield f"{label} {owner.id}", resource.artefact


def _manifests(root: Path, bench: Bench) -> Iterator[str]:
    """A manifest that exists must be in sha256sum format."""
    named = [d.manifest for d in bench.datasets]
    named += [i.manifest for i in bench.inputs]
    named += [artefact.manifest for _, artefact in _artefacts(bench)]
    for path in dict.fromkeys(named):
        if path and (root / path).is_file():
            try:
                hashing.read_manifest(root / path)
            except (hashing.HashError, UnicodeDecodeError) as error:
                yield str(error).replace(f"{root}/", "")


def _named_files(
    bench: Bench, truths: tuple[Truth, ...]
) -> Iterator[tuple[str, str, str]]:
    for d in bench.datasets:
        for kind in ("manifest", "samples", "pairs"):
            yield f"dataset {d.id}", kind, getattr(d, kind)
    for item in bench.inputs:
        for kind in ("manifest", "sample_files"):
            yield f"input {item.id}", kind, getattr(item, kind)
    for tree in bench.trees:
        yield f"tree {tree.id}", "differences", tree.differences
    for tool in bench.tools:
        yield f"tool {tool.id}", "wrapper", tool.wrapper
    for analysis in bench.analyses:
        for path in analysis.protocol_files:
            yield f"analysis {analysis.id}", "protocol", path
    for where, artefact in _artefacts(bench):
        yield where, "manifest", artefact.manifest
    for truth in truths:
        yield f"truth {truth.id}", "pairs", truth.pairs
        yield f"truth {truth.id}", "labels", truth.labels


def _files(root: Path, bench: Bench, truths: tuple[Truth, ...]) -> Iterator[str]:
    for where, kind, path in _named_files(bench, truths):
        if path and not (root / path).is_file():
            yield f"{where}: {kind} file {path} does not exist"


def _left_out(root: Path, bench: Bench) -> Iterator[str]:
    """A path left out of the subject hash must be there: a misspelt one would
    leave nothing out."""
    for path in bench.not_subject_code:
        if not (root / path).exists():
            yield f"bench.toml: project: not_subject_code: {path} does not exist"


def no_effect(bench: Bench) -> list[str]:
    """A warning for each declared key that 0.1 reads and does nothing with."""
    keys = (
        ("tool", bench.tools, ("runtime", "ranked_output")),
        ("converter", bench.converters, ("runtime",)),
        ("dataset", bench.datasets, ("depths", "seeds")),
    )
    return [
        f"{label} {item.id}: '{key}' is recorded but has no effect in 0.1"
        for label, items, names in keys
        for item in items
        for key in names
        if getattr(item, key)
    ]


def cross_check(root: Path, bench: Bench, truths: tuple[Truth, ...]) -> list[str]:
    return [
        *_repeats(bench, truths),
        *_file_names(bench, truths),
        *_sample_ids(root, bench),
        *_subject(bench),
        *_references(bench),
        *_runnable(bench),
        *_primaries(bench),
        *_limits(bench),
        *checks32(bench, truths),
        *_files(root, bench, truths),
        *_left_out(root, bench),
        *_manifests(root, bench),
        *command_problems(root, bench),
    ]
