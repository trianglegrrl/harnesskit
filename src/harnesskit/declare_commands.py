"""Checks on the commands a declaration names: templates and hashed paths."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from harnesskit import commands, install, pipeline, templates
from harnesskit.declare_model import Bench, Config, Converter, Tool


def _unknown(where: str, key: str, command: tuple, known: set[str]) -> Iterator[str]:
    for token in command:
        for name in templates.names(token):
            if name not in known:
                yield f"{where}: {key} uses unknown '{{{name}}}'"


def _config_templates(bench: Bench, tool: Tool, config: Config) -> Iterator[str]:
    where, tree = f"config {config.id}", commands.tree_of(bench, config)
    for name, value in config.values.items():
        if templates.PATTERN.search(str(value)):
            yield f"{where}: value '{name}' contains template syntax"
        if name in templates.RESERVED or name.startswith("resource:"):
            yield f"{where}: value '{name}' is the name of a template"
    ids = [r.id for r in commands.resources(tool, tree)]
    for name in sorted({i for i in ids if ids.count(i) > 1}):
        yield f"{where}: resource '{name}' is declared by both the tool and the tree"
    known = {*templates.RESERVED, *config.values, *(f"resource:{i}" for i in ids)}
    yield from _unknown(where, "run", tool.run, known)
    yield from _unknown(where, "prepare", config.prepare, known - {"input", "output"})


def _emptied_work(tool: Tool, config: Config) -> Iterator[str]:
    """prepare runs inside the install step, which a reused install skips: what
    it wrote to {work} is then not there."""
    prepare = config.prepare or tool.prepare
    used = install.version_uses(tool)
    used = used or install.named_in(tool.run, tool.prepare, config.prepare)
    if used and any("{work}" in token for token in prepare):
        yield (
            f"config {config.id}: its prepare names {{work}} and it uses an "
            "{install}: a reused install skips prepare, so {work} would be "
            "empty; write everything prepare makes under {install}"
        )


def _templates(bench: Bench) -> Iterator[str]:
    for tool in bench.tools:
        own = {"artefact", "artefact_dir", "install"}
        own |= {f"resource:{r.id}" for r in tool.resources}
        where = f"tool {tool.id}"
        # it runs once for all of the tool's configs: nothing that differs
        # between them, so no {threads}, {cpus}, {tree} or config value
        yield from _unknown(where, "prepare", tool.prepare, own | {"work"})
        yield from _unknown(where, "version_cmd", tool.version_cmd, own)
        for config in bench.configs:
            if config.tool == tool.id:
                yield from _config_templates(bench, tool, config)
                yield from _emptied_work(tool, config)


def _refused(
    where: str, key: str, built: pipeline.Built, known: set[str]
) -> Iterator[str]:
    """Every token must be one that execution would understand too."""
    for problem in built.problems:
        name = problem.partition("no value for '")[2].rstrip("'")
        declared = name in ("artefact", "artefact_dir", "tree")
        declared = declared or name.startswith("resource:")  # reported as missing
        if not name or (name in known and not declared):
            yield f"{where}: {key} has {problem}"


def _unhashed(
    root: Path, where: str, key: str, named: tuple[str, ...], allowed: set[str]
) -> Iterator[str]:
    for path in named:
        if not templates.within(path, allowed):
            yield f"{where}: {key} names {path}, which is not hashed"


def _tool_commands(
    bench: Bench, tool: Tool, configs: list[Config]
) -> Iterator[tuple[str, tuple[str, ...], Config | None]]:
    """Each command that would be executed, with the config it would be for."""
    yield "version_cmd", tool.version_cmd, None
    for config in configs:
        yield f"run of {config.id}", tool.run, config
        yield f"prepare of {config.id}", config.prepare or tool.prepare, config
    if not configs:  # nothing to run: only what the commands name is checked
        yield "run", tool.run, None
        yield "prepare", tool.prepare, None


def _tool_paths(root: Path, bench: Bench, tool: Tool) -> Iterator[str]:
    configs = [c for c in bench.configs if c.tool == tool.id]
    rules = commands.rules(bench, tool)
    where = f"tool {tool.id}"
    for key, command, config in _tool_commands(bench, tool, configs):
        tree = commands.tree_of(bench, config) if config else None
        values = commands.declared_values(root, tool, tree, config)
        built = pipeline.build(root, command, values, rules)
        if config or key == "version_cmd":
            known = set(templates.RESERVED) | set(values)
            yield from _refused(where, key, built, known)
        kind = key.split(" of ")[0]
        yield from _unhashed(root, where, kind, built.paths, set(rules.hashed))


def _converter_problems(root: Path, bench: Bench, item: Converter) -> Iterator[str]:
    where = f"converter {item.id}"
    own = {"artefact", "artefact_dir", *(f"resource:{r.id}" for r in item.resources)}
    run_known = own | {"input", "output", "work", "threads"}
    yield from _unknown(where, "run", item.run, run_known)
    yield from _unknown(where, "version_cmd", item.version_cmd, own)
    rules = commands.rules(bench, item)
    values = commands.declared_values(root, item, None, None)
    for key, command in (("run", item.run), ("version_cmd", item.version_cmd)):
        built = pipeline.build(root, command, values, rules)
        yield from _refused(where, key, built, set(values))
        yield from _unhashed(root, where, key, built.paths, set(rules.hashed))


def command_problems(root: Path, bench: Bench) -> list[str]:
    root = root.resolve()
    found = [*_templates(bench)]
    for tool in bench.tools:
        if tool.status == "run":
            found += _tool_paths(root, bench, tool)
    for item in bench.converters:
        found += _converter_problems(root, bench, item)
    return list(dict.fromkeys(found))
