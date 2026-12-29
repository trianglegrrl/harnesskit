"""Preparation, installation and input conversion: run once, timed apart."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path

from harnesskit import environment, hashing, install, pipeline, protocol
from harnesskit.declare_checks32 import AS_PUBLISHED
from harnesskit.declare_model import Config, Converter, Input
from harnesskit.launch import Machine, argv_for, failure, launch
from harnesskit.launch import values_for
from harnesskit.runexec import Source
from harnesskit.runplan import Job, RunError
from harnesskit.pipeline import Rules

_CONVERSION_TIMEOUT_S = 24 * 3600


def _timed(
    machine: Machine,
    what: str,
    argv: list[str],
    cwd: Path,
    timeout_s: float,
    keep_logs: bool,
    env: dict[str, str],
) -> dict:
    log = cwd.parent / f"{cwd.name}.log"
    errors = log.with_suffix(".err")
    outcome = launch(machine, argv, cwd, log, errors, timeout_s, env)
    if not keep_logs:  # they can quote the input
        log.unlink(missing_ok=True)
        errors.unlink(missing_ok=True)
    return {
        "what": what,
        "command": argv,
        "wall_s": outcome.wall_s,
        "cpu_s": outcome.cpu_s,
        "peak_bytes": outcome.peak_bytes,
        "publishable": outcome.publishable,
        "exit_status": outcome.exit_status,
        "failed": failure(outcome, timeout_s),
    }


def work_key(config: Config) -> str:
    """What shares one prepare: a config with its own, or every other config of
    a tool. The prefix keeps a config id and an equal tool id apart."""
    return f"config-{config.id}" if config.prepare else f"tool-{config.tool}"


def prepare(
    machine: Machine, job: Job, work: Path, directory: Path | None = None
) -> dict | None:
    """Run the config's or tool's prepare in its work directory."""
    command = job.config.prepare or job.tool.prepare
    if not command:
        return None
    values = values_for(machine.root, job, work, directory)
    argv = argv_for(machine.root, command, values, job.rules)
    what = f"prepare of {work_key(job.config)}"
    public = job.dataset.public
    env = environment.build(job.passed)
    if job.tool.prepare_network:  # declared: it has to fetch something
        machine = dataclasses.replace(machine, prefix=())
    step = _timed(machine, what, argv, work, job.tool.timeout_s, public, env)
    if step["failed"] and machine.prefix:
        step["failed"] += (
            "; it ran with no network: a prepare that must download needs "
            "prepare_network = true on its tool"
        )
    return step


def installed(machine: Machine, job: Job, work: Path, directory: Path) -> dict:
    """Fill `{install}` once; later runs check it holds the same files."""
    stored = directory.with_name(f"{directory.name}.json")
    if stored.is_file():
        record = json.loads(stored.read_text(encoding="utf-8"))
        install.verify(directory, record["manifest"])
        # the stored label is of whichever config installed it first
        kind = record["what"].partition(" of ")[0]
        return record | {"what": f"{kind} of {work_key(job.config)}", "reused": True}
    if directory.exists():
        install.set_aside(directory)
    directory.mkdir(parents=True)
    step = prepare(machine, job, work, directory) or {
        "what": f"install of {work_key(job.config)}",
        "failed": "",
    }
    record = step | {"install": directory.name}
    if step["failed"]:
        return record | {"manifest": "", "reused": False}
    record["manifest"] = install.manifest(directory)
    with open(stored, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return record | {"reused": False}


def converts(job: Job) -> bool:
    return job.input.made_by != AS_PUBLISHED


def _listed(root: Path, item: Input, folder: Path) -> Path:
    """The files of an input, checked against its manifest: one path."""
    entries = hashing.read_manifest(root / item.manifest)
    for entry in entries:
        target = folder / entry.path
        if not target.is_file() or hashing.sha256_file(target) != entry.sha256:
            state = "changed" if target.is_file() else "missing"
            raise RunError(f"input {item.id}: {entry.path}: {state}")
    return folder / entries[0].path if len(entries) == 1 else folder


def published(root: Path, job: Job) -> Path:
    """The source every conversion starts from, checked."""
    first = job.chain[0]
    return _listed(root, first, (root / first.manifest).parent)


def _version(
    machine: Machine,
    converter: Converter,
    values: dict,
    rules: Rules,
    env: dict[str, str],
) -> str:
    if not converter.version_cmd:
        return "not declared"
    argv = argv_for(machine.root, converter.version_cmd, values, rules)
    try:
        return protocol.run_version(machine.root, argv, env, prefix=machine.prefix)
    except protocol.ProtocolError as error:
        return f"version_cmd failed: {error}"


def convert(
    machine: Machine,
    job: Job,
    item: Input,
    source: Path,
    folder: Path,
    check: Callable[[], None],
) -> tuple[dict, Path]:
    """Run one conversion into `folder`; returns its record and the result.
    `check` re-verifies the hashed files after each process."""
    converter = job.converters[item.made_by]
    rules = job.converter_rules[item.made_by]
    root = machine.root
    values = {f"resource:{r.id}": root / r.artefact.path for r in converter.resources}
    values |= {"artefact": root / converter.artefact.path, "threads": 1}
    values["artefact_dir"] = pipeline.artefact_dir(root, converter.artefact)
    values |= {"input": source, "output": folder, "work": folder}
    argv = argv_for(root, converter.run, values, rules)
    what = f"conversion of {item.id}"
    limit = converter.timeout_s or _CONVERSION_TIMEOUT_S
    env = environment.build(job.project_passed)
    record = _timed(machine, what, argv, folder, limit, job.dataset.public, env)
    check()
    if record["failed"]:
        raise RunError(f"{what} failed: {record['failed']}")
    record |= {"input": item.id, "from_input": item.from_input}
    record |= {"converter": converter.id}
    record["tool_version"] = _version(machine, converter, values, rules, env)
    check()
    return record, _listed(root, item, folder)


def source_of(root: Path, job: Job, converted: Path | None) -> Source:
    """What {input} stands for, checked against the input manifest."""
    base = converted or (root / job.input.manifest).parent
    batch = _listed(root, job.input, base)
    if job.tool.invocation != "per-sample":
        return Source(batch, {})
    listed = {e.path for e in hashing.read_manifest(root / job.input.manifest)}
    return Source(batch, _sample_files(root, job, base, listed))


def _sample_files(root: Path, job: Job, base: Path, listed: set[str]) -> dict:
    if not job.input.sample_files:
        raise RunError(f"input {job.input.id}: a per-sample tool needs sample_files")
    table = (root / job.input.sample_files).read_text(encoding="utf-8")
    pairs = dict(line.split("\t", 1) for line in table.splitlines() if "\t" in line)
    for sample in job.samples:
        if pairs.get(sample) not in listed:
            raise RunError(
                f"input {job.input.id}: sample {sample} has no file in the manifest"
            )
    return {sample: base / pairs[sample] for sample in job.samples}
