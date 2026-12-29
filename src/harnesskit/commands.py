"""What a tool's or converter's commands may execute, from the declarations;
and finding a launcher. The checks and the executor both ask here."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from harnesskit import pipeline
from harnesskit.declare_checks32 import source_chain
from harnesskit.declare_model import Bench, Config, Converter, Tool, Tree
from harnesskit.pipeline import Rules


class LauncherError(Exception):
    """A declared launcher cannot be found."""


def tree_of(bench: Bench, config: Config) -> Tree | None:
    return next((t for t in bench.trees if t.id == config.tree), None)


def resources(*owners: Tool | Tree | Converter | None) -> list:
    return [r for owner in owners if owner for r in owner.resources]


def declared_values(
    root: Path,
    owner: Tool | Converter,
    tree: Tree | None = None,
    config: Config | None = None,
) -> dict[str, object]:
    """Every value a command of this owner has before anything runs, the
    places the kit will make as stand-ins. The one source for working out what
    a command names."""
    values: dict[str, object] = dict(config.values) if config else {}
    values |= pipeline.unknown()
    for r in resources(owner, tree):
        values[f"resource:{r.id}"] = root / r.artefact.path
    if owner.artefact and owner.artefact.path:
        values["artefact"] = root / owner.artefact.path
        values["artefact_dir"] = pipeline.artefact_dir(root, owner.artefact)
    if tree and tree.artefact and tree.artefact.path:
        values["tree"] = root / tree.artefact.path
    values["threads"] = config.threads if config else 1
    values["cpus"] = config.cpus if config else None
    return values


def protocol_files(bench: Bench, configs: list[Config]) -> set[str]:
    """Listed by every analysis that runs these configs; by any, if none does."""
    used = {name for config in configs for name in config.analysis}
    listed = [set(a.protocol_files) for a in bench.analyses if a.id in used]
    if listed:
        return set.intersection(*listed)
    return {path for a in bench.analyses for path in a.protocol_files}


def _files(*items) -> set[str]:
    return {Path(a.path).as_posix() for a in items if a and a.path}


def tool_hashed(bench: Bench, tool: Tool) -> set[str]:
    configs = [c for c in bench.configs if c.tool == tool.id]
    trees = [tree_of(bench, c) for c in configs]
    found = _files(tool.artefact, *(t.artefact for t in trees if t))
    found |= _files(*(r.artefact for r in resources(tool, *trees)))
    return found | protocol_files(bench, configs) | {tool.wrapper} - {""}


def converted_by(bench: Bench, item: Converter) -> list[Config]:
    """The configs whose input this converter has a part in making."""
    made = {i.id for i in bench.inputs if i.made_by == item.id}
    found = []
    for config in bench.configs:
        source = next((i for i in bench.inputs if i.id == config.input), None)
        chain = source_chain(bench, source) if source else None
        if made & {i.id for i in chain or ()}:
            found.append(config)
    return found


def converter_hashed(bench: Bench, item: Converter) -> set[str]:
    found = _files(item.artefact, *(r.artefact for r in item.resources))
    return found | protocol_files(bench, converted_by(bench, item))


def rules(bench: Bench, owner: Tool | Converter) -> Rules:
    hashed = converter_hashed if isinstance(owner, Converter) else tool_hashed
    return Rules(bench.launchers, frozenset(hashed(bench, owner)))


def launcher(name: str) -> str:
    """The absolute path of a launcher found by name on PATH."""
    found = shutil.which(name)
    if not found or not os.path.isabs(found):
        raise LauncherError(f"launcher {name} is not found on PATH")
    return found


def missing_launchers(bench: Bench) -> list[str]:
    """The declared launchers a command starts with that this machine lacks.
    A warning: the declarations may be run on another."""
    run = [t for t in bench.tools if t.status == "run"]
    listed = [c for t in run for c in (t.run, t.prepare, t.version_cmd)]
    listed += [c.prepare for c in bench.configs]
    listed += [c for i in bench.converters for c in (i.run, i.version_cmd)]
    names = dict.fromkeys(c[0] for c in listed if c)
    used = [n for n in names if n in bench.launchers]
    return [f"launcher {n} is not found on PATH" for n in used if not shutil.which(n)]
