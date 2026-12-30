"""Which configurations a run covers, and everything checked before any
command is executed."""

from __future__ import annotations

from collections.abc import Mapping
import shutil
from dataclasses import dataclass
from pathlib import Path

from harnesskit import (
    environment,
    artefacts,
    commands,
    declare,
    gitrepo,
    hashing,
    ids,
    methodlog,
    templates,
)
from harnesskit import mirror, pipeline
from harnesskit.declare_checks32 import source_chain
from harnesskit.declare_model import Config, Converter, Dataset, Input, Tool, Tree

_NEEDED = ("artefact", "resources", "run", "prepare", "values", "made_by")
_NEEDED += ("manifest", "sample_files", "samples", "path", "from_input")


class RunError(Exception):
    """The run is refused or cannot go on."""


@dataclass(frozen=True)
class Job:
    config: Config
    tool: Tool
    dataset: Dataset
    input: Input
    tree: Tree
    samples: tuple[str, ...]
    max_no_call: float | None  # None: an unscored run with no limit yet
    max_failed: float
    keep: bool  # whether parsed calls and raw output may stay on disk
    chain: tuple[Input, ...]  # the published input, then each conversion
    converters: Mapping[str, Converter]
    rules: pipeline.Rules
    converter_rules: Mapping[str, pipeline.Rules]
    passed: tuple[str, ...] = ()  # the caller's variables the tool is given
    project_passed: tuple[str, ...] = ()  # and those a converter is


def _samples(root: Path, dataset: Dataset) -> tuple[str, ...]:
    names = ids.sample_ids(root / dataset.samples)
    if not names or len(set(names)) != len(names):
        raise RunError(f"{dataset.samples}: needs one or more different sample ids")
    if bad := [found for n in names if (found := ids.problem(n))]:
        raise RunError(f"{dataset.samples}: {bad[0]}")
    return names


def _no_call_limit(analysis, config: Config, pilot: bool) -> float | None:
    """The config's limit, else the analysis's; only a pilot may have none."""
    for limit in (config.max_no_call, analysis.max_no_call):
        if limit is not None:
            return limit
    if pilot:
        return None
    raise RunError(
        f"config {config.id}: no 'max_no_call' here or in analysis {analysis.id}"
    )


def _job(root: Path, bench, analysis, config: Config, pilot: bool) -> Job:
    tool = next(t for t in bench.tools if t.id == config.tool)
    source = next(i for i in bench.inputs if i.id == config.input)
    dataset = next(d for d in bench.datasets if d.id == source.dataset)
    if not tool.run:
        raise RunError(f"tool {tool.id} has no run command")

    chain = source_chain(bench, source)
    converters = {c.id: c for c in bench.converters}

    def limit(name: str) -> float:
        own, default = getattr(config, name), getattr(analysis, name)
        return own if own is not None else default if default is not None else 0.0

    used = {i.made_by: converters[i.made_by] for i in chain[1:]}
    return Job(
        rules=commands.rules(bench, tool),
        converter_rules={k: commands.rules(bench, v) for k, v in used.items()},
        config=config,
        tool=tool,
        dataset=dataset,
        input=source,
        tree=next(t for t in bench.trees if t.id == config.tree),
        samples=_samples(root, dataset),
        max_no_call=_no_call_limit(analysis, config, pilot),
        max_failed=limit("max_failed"),
        keep=not pilot or dataset.pilot_only,
        chain=chain,
        converters=used,
        passed=(*bench.env_pass, *tool.env_pass),
        project_passed=bench.env_pass,
    )


def _unfilled(loaded: declare.Declarations, jobs: tuple[Job, ...]) -> None:
    """A pilot may run on a draft, but not on placeholders it would use."""
    owners = {
        f"{label} {item.id}:"
        for job in jobs
        for label, item in (
            ("tool", job.tool),
            ("config", job.config),
            *(("input", item) for item in job.chain),
            *(("converter", item) for item in job.converters.values()),
            ("dataset", job.dataset),
            ("tree", job.tree),
        )
    }
    for text in loaded.placeholders:
        owner, _, rest = text.partition(": ")
        key = rest.split(" ")[0].split(".")[0].split("[")[0]
        if f"{owner}:" in owners and key in _NEEDED:
            raise RunError(f"placeholder in what the run needs: {text}")


def select(
    root: Path, loaded: declare.Declarations, analysis: str, pilot: bool
) -> tuple[Job, ...]:
    bench = loaded.bench
    found = [a for a in bench.analyses if a.id == analysis]
    if not found:
        raise RunError(f"analysis '{analysis}' is not declared in bench.toml")
    runs = {tool.id for tool in bench.tools if tool.status == "run"}
    jobs = tuple(
        _job(root, bench, found[0], config, pilot)
        for config in bench.configs
        if analysis in config.analysis and config.tool in runs
    )
    if not jobs:
        raise RunError(f"no configuration to run for {analysis}")
    _unfilled(loaded, jobs)
    return jobs


def check_results(root: Path, results: Path, jobs: tuple[Job, ...]) -> None:
    if results.exists():
        raise RunError(f"{results} already exists; results are never overwritten")
    try:
        top = gitrepo.top(root) or root
    except gitrepo.GitError as error:
        raise RunError(str(error)) from None
    private = [job.dataset.id for job in jobs if not job.dataset.public]
    if private and results.resolve().is_relative_to(top.resolve()):
        raise RunError(
            f"dataset {private[0]} is not public: the results directory must not "
            "be inside the repository"
        )


def check_unexplained(root: Path, analysis: str, results: Path) -> None:
    """A scored run cannot use a results directory name that an explanation of
    this analysis already uses: the entry, about an earlier run, would be taken
    at export to explain this one."""
    for entry in methodlog.parse(methodlog.read_log(root)):
        names = {name.partition("/")[0] for name in methodlog.explained(entry)}
        if entry.fields.get("Analysis") == analysis and results.name in names:
            raise RunError(
                f"{methodlog.LOG_PATH} entry {entry.number} already explains a run "
                f"of a results directory named {results.name}: use a new results "
                "directory"
            )


def _declared_items(job: Job) -> list:
    """Every artefact and resource a job executes or reads, but its input."""
    owners = (job.tool, job.tree, *job.converters.values())
    items = [o.artefact for o in owners]
    return items + [r.artefact for o in owners for r in o.resources]


def parser_file(root: Path, job: Job) -> str:
    """The parser's source, relative to the project; "" when there is none."""
    source = declare.parser_source(root, job.tool.parser) if job.tool.parser else None
    return source.relative_to(root).as_posix() if source else ""


def environments(bench, jobs: tuple[Job, ...]) -> dict[str, dict]:
    """For run.json: what each configuration and conversion was given."""
    found = {}
    for job in jobs:
        passed = (*bench.env_pass, *job.tool.env_pass)
        found[job.config.id] = environment.record(passed)
        for converter in job.converters.values():
            label = f"converter {converter.id}"
            found[label] = environment.record(bench.env_pass)
    return found


def prepare_network(jobs: tuple[Job, ...]) -> dict[str, bool]:
    """For run.json: each tool with a prepare, and whether it has the network."""
    return {
        job.tool.id: job.tool.prepare_network
        for job in jobs
        if job.config.prepare or job.tool.prepare
    }


def isolated_by_kind(jobs: tuple[Job, ...], isolated: bool) -> dict[str, bool]:
    """For run.json: each kind of declared command the run has, and whether it
    ran with no network. One prefix serves all, so none is left to differ."""
    converters = [c for job in jobs for c in job.converters.values()]
    owners = [*(job.tool for job in jobs), *converters]
    present = {
        "run": True,
        "prepare": bool(prepare_network(jobs)),
        "conversion": bool(converters),
        "version_cmd": any(owner.version_cmd for owner in owners),
    }
    found = {kind: isolated for kind, there in present.items() if there}
    if any(prepare_network(jobs).values()):
        found["prepare"] = False
    return found


def _commands(root: Path, job: Job) -> list[tuple[tuple[str, ...], dict]]:
    """Each command of a job with the declared values it would be given."""
    tool, config = job.tool, job.config
    own = commands.declared_values(root, tool, job.tree, config)
    found = [(tool.run, own), (config.prepare or tool.prepare, own)]
    found.append((tool.version_cmd, commands.declared_values(root, tool)))
    for converter in job.converters.values():
        theirs = commands.declared_values(root, converter)
        found += [(converter.run, theirs), (converter.version_cmd, theirs)]
    return found


def _scripts(root: Path, job: Job) -> list[str]:
    """The files in the repository that the commands of a job name."""
    named = [job.tool.wrapper] if job.tool.wrapper else []
    named.append(parser_file(root, job))
    for command, values in _commands(root, job):
        named += pipeline.paths(root, command, values)
    return [path for path in dict.fromkeys(named) if (root / path).is_file()]


def hashed_files(root: Path, job: Job) -> set[Path]:
    """Every file of a job that is under a hash, one by one."""
    items = [item for item in _declared_items(job) if item]
    named = (*_scripts(root, job), *job.rules.hashed)
    return mirror.verified(root, items, named)


def launchers(jobs: tuple[Job, ...]) -> dict[str, dict[str, str]]:
    """Each launcher the jobs use, where it was found and what it was."""
    found: dict[str, dict[str, str]] = {}
    for job in jobs:
        commands_ = [job.tool.run, job.tool.prepare, job.config.prepare]
        commands_.append(job.tool.version_cmd)
        for converter in job.converters.values():
            commands_ += [converter.run, converter.version_cmd]
        for command in commands_:
            first = pipeline.launcher_name(command, job.config.values)
            name = first
            if name in job.rules.launchers and name not in found:
                if shutil.which(name):
                    where = commands.launcher(name)
                    digest = hashing.sha256_file(Path(where))
                    found[name] = {"path": where, "sha256": digest}
    return found


def fingerprint(root: Path, job: Job) -> dict[str, str]:
    """The hash now of everything a job executes or reads besides its input."""
    items = [item for item in _declared_items(job) if item]
    found = {item.path: artefacts.digest(root, item) for item in items}
    for path in _scripts(root, job):
        found[path] = hashing.sha256_file(root / path)
    return found


def _check_declared(root: Path, job: Job) -> None:
    for item in _declared_items(job):
        if not (item and item.path and (item.sha256 or item.manifest)):
            raise RunError(f"tool {job.tool.id} or its tree has no declared hash")
        if problems := artefacts.problems(root, item):
            raise RunError(f"not as declared, nothing run: {problems[0]}")


def preflight(
    root: Path, jobs: tuple[Job, ...], record: dict | None
) -> dict[str, dict[str, str]]:
    """Check every job before the first is run; with a lock, scripts must also
    be as locked. Returns each job's fingerprint."""
    found = {}
    for job in jobs:
        _check_declared(root, job)
        if record:
            locked = record["protocol"]["files"]
            declared = [item.path for item in _declared_items(job)]
            for path in _scripts(root, job):
                if templates.within(path, declared):
                    continue  # covered by the declared hash, checked above
                if locked.get(path) != hashing.sha256_file(root / path):
                    raise RunError(f"not as locked, nothing run: {path}")
        found[job.config.id] = fingerprint(root, job)
    return found


def unchanged(root: Path, job: Job, before: dict[str, str]) -> None:
    now = fingerprint(root, job)
    if now != before:
        changed = sorted(k for k in {*now, *before} if before.get(k) != now.get(k))
        raise RunError(f"{', '.join(changed)} changed since the run began")
