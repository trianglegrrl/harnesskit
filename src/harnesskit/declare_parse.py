"""Turn the TOML data into declarations."""

from __future__ import annotations

import re

from pathlib import Path

from harnesskit import declare_model as model
from harnesskit import environment, ids
from harnesskit import launchers as launchers_known
from harnesskit import declare_parse32 as more
from harnesskit.declare_read import Table, rows

TRUTH_KINDS = (
    "independent-data",
    "pair-consistency",
    "self-consistency",
    "simulated",
    "tool-made",
)
_REMOTE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
_LAUNCHER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*")
_PARSER = re.compile(r"[A-Za-z_]\w*(\.[A-Za-z_]\w*)*:[A-Za-z_]\w*")


def _analysis(name: str, data: object, problems: list[str]) -> model.Analysis:
    table = Table(data if isinstance(data, dict) else {}, f"analysis {name}", problems)
    table.only(*more.keys(model.Analysis, but=("id",)))
    return model.Analysis(
        id=name,
        inclusion_rule=table.text("inclusion_rule"),
        scoring_trees=table.strings("scoring_trees"),
        protocol_files=table.strings("protocol_files"),
        max_no_call=table.share("max_no_call"),
        max_failed=table.share("max_failed"),
        criterion=more.criteria(table, problems),
        canary_conflict_floor=table.share("canary_conflict_floor"),
    )


def _tree(table: Table) -> model.Tree:
    table.only(*more.keys(model.Tree, but=("built_in",)))
    adapted_from = table.text("adapted_from", required=False)
    inside = more.built_in(table)
    mapping = table.text("mapping", required=False)
    if mapping and not _PARSER.fullmatch(mapping):
        table.problem("'mapping' must be 'module:function'")
    return model.Tree(
        id=table.text("id"),
        artefact=None if inside else table.artefact(url=True),
        terms=table.text("terms"),
        adapted_from=adapted_from,
        differences=table.text(
            "differences", required=bool(adapted_from) and not inside
        ),
        resources=table.resources(),
        differences_unknown=table.text("differences_unknown", required=False),
        mapping=mapping,
        terms_state=more.terms_state(table),
        built_in=inside,
    )


def _subject(table: Table, status: str) -> tuple[bool, str, tuple[str, ...]]:
    """The subject mark, and the version it needs for the lock."""
    subject = table.flag("subject", required=False)
    version = table.text("version", required=False)
    version_cmd = table.strings("version_cmd")
    if subject and status == "excluded":
        table.problem("an excluded tool cannot be the subject")
    if subject and not {"version", "version_cmd"} & table.data.keys():
        table.problem("'version' or 'version_cmd' is required")
    return subject, version, version_cmd


def _tool(table: Table) -> model.Tool:
    table.only(*more.keys(model.Tool))
    status = more.choice(table, "status", ("run", "excluded"), required=True)
    runs = status == "run"
    subject, version, version_cmd = _subject(table, status)
    parser = table.text("parser", required=runs)
    if parser and not _PARSER.fullmatch(parser):
        table.problem("'parser' must be 'module:function'")
    _no_env_table(table)
    return model.Tool(
        id=table.text("id"),
        status=status,
        reason=table.text("reason", required=status == "excluded"),
        subject=subject,
        version=version,
        artefact=table.artefact(required=runs),
        terms=table.text("terms", required=runs),
        runtime=table.text("runtime", required=False),
        version_cmd=version_cmd,
        settings_source=table.text("settings_source", required=runs),
        invocation=more.choice(table, "invocation", ("batch", "per-sample"), False),
        stochastic=table.flag("stochastic", required=False),
        timeout_s=table.count("timeout_s", required=runs),
        prepare=table.strings("prepare"),
        run=table.strings("run"),
        output=more.choice(table, "output", ("file", "directory", "stdout"), False),
        wrapper=table.text("wrapper", required=False),
        parser=parser,
        ranked_output=table.text("ranked_output", required=False),
        resources=table.resources(),
        terms_state=more.terms_state(table),
        cwd=more.choice(table, "cwd", ("{work}", "{artefact_dir}"), False) or "{work}",
        cannot_read_exit=_exit_codes(table),
        env_pass=_env_pass(table),
        prepare_network=bool(table.flag("prepare_network", required=False)),
    )


def _no_env_table(table: Table) -> None:
    """A value set here would be a second way to reach a file or load code."""
    if table.mapping("env"):
        table.problem("'env': set it in a hashed wrapper script")


def _env_pass(table: Table) -> tuple[str, ...]:
    names = table.strings("env_pass")
    for name in names:
        if problem := environment.problem(name):
            table.problem(f"env_pass: {problem}")
    return names


def _exit_codes(table: Table) -> tuple[int, ...]:
    codes = table.numbers("cannot_read_exit", whole=True, required=False)
    if all(1 <= code <= 255 for code in codes):
        return codes
    table.problem("'cannot_read_exit' must list exit codes from 1 to 255")
    return ()


def _dataset(table: Table) -> model.Dataset:
    table.only(*more.keys(model.Dataset))
    source = table.text("derived_from", required=False)
    derived = "derived_from" in table.data
    return model.Dataset(
        id=table.text("id"),
        public=table.flag("public", required=False),
        pilot_only=table.flag("pilot_only", required=False),
        manifest=table.text("manifest"),
        samples=table.text("samples"),
        pairs=table.text("pairs", required=False),
        derived_from=source,
        made_by=table.strings("made_by", required=derived),
        depths=table.numbers("depths", whole=False, required=False),
        seeds=table.numbers("seeds", whole=True, required=False),
    )


def _input(table: Table) -> model.Input:
    table.only(*more.keys(model.Input))
    return model.Input(
        id=table.text("id"),
        dataset=table.text("dataset"),
        tools=table.strings("tools", required=True),
        format=table.text("format"),
        made_by=table.text("made_by"),
        manifest=table.text("manifest"),
        sample_files=table.text("sample_files", required=False),
        from_input=table.text("from_input", required=False),
    )


def _config(table: Table) -> model.Config:
    table.only(*more.keys(model.Config))
    variant = table.text("variant", required=False)
    if variant and not more.is_placeholder(variant) and (wrong := ids.problem(variant)):
        table.problem(f"'variant': {wrong}")
    return model.Config(
        variant=variant,
        id=table.text("id"),
        analysis=table.strings("analysis", required=True),
        tool=table.text("tool"),
        input=table.text("input"),
        tree=table.text("tree"),
        values=table.mapping("values"),
        threads=table.count("threads"),
        repetitions=table.count("repetitions"),
        primary=table.flag("primary"),
        max_no_call=table.share("max_no_call"),
        max_failed=table.share("max_failed"),
        prepare=table.strings("prepare"),
        cpus=table.count("cpus", required=False),
    )


def _directories(
    project: Table, key: str, default: list[str], what: str = "directories"
) -> tuple[str, ...]:
    """A list of directories (or paths) below the project."""
    found = project.data.get(key, default)
    good = isinstance(found, list) and all(
        isinstance(d, str) and Path(d).parts and not Path(d).is_absolute()
        for d in found
    )
    if good and not any(".." in Path(d).parts for d in found):
        return tuple(Path(d).as_posix() for d in found)
    project.problem(f"'{key}' must list {what} inside the project")
    return ()


def _project(top: Table) -> dict:
    """What [project] sets of a Bench: the shared remote, needed for a lock, the
    launchers and the rest."""
    project = top.table("project")
    if project is None:
        return {"remote": ""}
    keys = ("remote", "launchers", "ignore_dirs", "env_pass", "protocol_code")
    keys += ("not_subject_code",)
    flags = ("require_network_isolation", "scoring_code_frozen", "strict_tree")
    project.only(*keys, *flags)
    remote = project.text("remote", required=False)
    if remote and not _REMOTE.fullmatch(remote):
        project.problem("'remote' must be the name of a git remote")
    launchers, table = {}, project.table("launchers")
    for name, options in table.data.items() if table else ():
        if not _LAUNCHER.fullmatch(name):
            table.problem(f"'{name}' must be a program's name, not a path")
        elif isinstance(options, list) and all(isinstance(o, str) for o in options):
            for found in launchers_known.problems(name, tuple(options)):
                table.problem(found)
            launchers[name] = tuple(options)
        else:
            table.problem(f"'{name}' must list the options it may take")
    isolate, frozen, strict = (project.flag(k, required=False) for k in flags)
    return {
        "remote": remote,
        "launchers": launchers,
        "ignore_dirs": _directories(project, "ignore_dirs", []),
        "env_pass": _env_pass(project),
        "require_network_isolation": bool(isolate),
        "scoring_code_frozen": bool(frozen),
        "strict_tree": bool(strict),
        "protocol_code": _directories(project, "protocol_code", ["harness"]),
        "not_subject_code": _directories(project, "not_subject_code", [], "paths"),
    }


def parse_bench(data: dict, problems: list[str]) -> model.Bench:
    top = Table(data, "bench.toml", problems)
    top.only(
        "project", "analysis", "tree", "tool", "converter", "dataset", "input", "config"
    )
    analyses = data.get("analysis", {})
    if not isinstance(analyses, dict):
        top.problem("'analysis' must be a table of tables ([analysis.<id>])")
        analyses = {}
    tools = tuple(map(_tool, rows(data, "tool", "tool", problems)))
    trees = map(_tree, rows(data, "tree", "tree", problems))
    converters = rows(data, "converter", "converter", problems)
    project = _project(top)
    return model.Bench(
        analyses=tuple(_analysis(n, d, problems) for n, d in analyses.items()),
        trees=tuple(more.resolve(tree, tools, problems) for tree in trees),
        tools=tools,
        converters=tuple(map(more.converter, converters)),
        datasets=tuple(map(_dataset, rows(data, "dataset", "dataset", problems))),
        inputs=tuple(map(_input, rows(data, "input", "input", problems))),
        configs=tuple(map(_config, rows(data, "config", "config", problems))),
        **project,
    )


_SHARES = ("reference_data", "conventions", "code", "people")
_PAIR_KINDS = ("pair-consistency", "self-consistency")


def _shares(table: Table) -> dict[str, tuple[str, ...]]:
    shares = table.table("shares")
    if shares is None:
        if "shares" not in table.data:
            table.problem("'shares' is required")
        return dict.fromkeys(_SHARES, ())
    shares.only(*_SHARES)
    return {key: shares.strings(key) for key in _SHARES}


def _truth(table: Table) -> model.Truth:
    table.only(*more.keys(model.Truth, but=_SHARES), "shares")
    kind = table.text("kind")
    if kind and kind not in TRUTH_KINDS:
        table.problem(f"'kind' must be one of {', '.join(TRUTH_KINDS)}")
    shares = _shares(table)
    reason = table.text("shares_reason", required=False)
    stated = any(table.data.get("shares", {}).values()) if "shares" in table.data else 0
    if not (stated or reason or table.data.get("shares_reason")):
        table.problem("'shares_reason' is required when 'shares' is empty")
    return model.Truth(
        id=table.text("id"),
        kind=kind,
        labels_made_by=table.text("labels_made_by"),
        shares_reason=reason,
        cannot_show=table.text("cannot_show"),
        config_pairs=table.pairs("config_pairs", kind == "self-consistency"),
        pairs=table.need("pairs")
        if kind in _PAIR_KINDS
        else table.text("pairs", False),
        labels=table.text("labels", required=False),
        dataset=table.text("dataset", required=False),
        **shares,
    )


def parse_truths(data: dict, problems: list[str]) -> tuple[model.Truth, ...]:
    Table(data, "truth.toml", problems).only("truth")
    return tuple(map(_truth, rows(data, "truth", "truth", problems)))
