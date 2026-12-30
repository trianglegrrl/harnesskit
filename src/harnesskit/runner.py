"""`hk bench run` (SPEC section 3): the gate, the order, and what is written."""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import platform
import tempfile
import dataclasses
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from harnesskit import (
    beside,
    held,
    environment,
    artefacts,
    cleantree,
    codecheck,
    commands,
    declare,
    gitrepo,
    hashing,
    identity,
    isolation,
    lock,
    measure,
    pipeline,
)
from harnesskit import install as installs
from harnesskit import (
    measure_linux,
    mirror,
    parsed,
    pinning,
    protocol,
    runplan,
    runprepare,
    sincelock,
)
from harnesskit.declare_model import Bench
from harnesskit.launch import Machine, argv_for, home, values_for
from harnesskit.measure import Measurer
from harnesskit.runplan import Job, RunError
from harnesskit.runstate import State

__all__ = ["RunError", "Summary", "run"]
_EXPECTED = (installs.InstallError, commands.LauncherError, pinning.PinningError)
_EXPECTED += (pipeline.UnresolvedError, measure.IsolationError, held.UnheldImport)


@dataclass(frozen=True)
class Summary:
    results: Path
    records: tuple[dict, ...]
    preparation: tuple[dict, ...]
    stochastic: dict[str, int]
    ignored: tuple[str, ...] = ()
    # configs of an unscored run that had no no-call limit to be flagged by
    no_limit: tuple[str, ...] = ()
    # files in no hash beside hashed ones: at the start, and as each appeared
    beside: dict | None = None

    @property
    def failed(self) -> int:
        return sum(r["status"] == "failed" for r in self.records)

    @property
    def unreadable(self) -> int:
        return sum(r["status"] == "cannot-read" for r in self.records)

    @property
    def flagged(self) -> int:
        return sum(bool(r.get("flags")) for r in self.records)


@dataclass(frozen=True)
class _Locked:
    name: str
    record: dict
    commit: str
    head: str  # HEAD when the run began
    ignore_dirs: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()  # in neither hash, different since the lock


def _unmoved(root: Path, locked: _Locked, excepted: tuple[Path, ...]) -> None:
    """The lock still verifies, the tree is as HEAD has it, and nothing has
    been put where hashed code would find it."""
    _same_head(root, locked)
    result = lock.verify(root, locked.name)
    if result.changes:
        raise RunError(
            f"lock {locked.name} does not verify: {', '.join(result.changes)}"
        )
    if changed := cleantree.unclean(root, locked.head):
        raise RunError(
            "the working tree is not clean against HEAD: " + ", ".join(changed[:5])
        )
    _no_strays(root, locked, excepted)


def _same_head(root: Path, locked: _Locked) -> None:
    now = gitrepo.head(root)
    if now != locked.head:
        raise RunError(
            f"HEAD moved during the run: it was {locked.head[:12]}, it is {now[:12]}"
        )


def _no_strays(root: Path, locked: _Locked, excepted: tuple[Path, ...]) -> None:
    """Cheap enough to repeat after every process, before anything is parsed."""
    _same_head(root, locked)
    hashed = locked.record["protocol"]["files"]
    found = cleantree.search(root, locked.head, hashed, excepted, locked.ignore_dirs)
    if found.links:
        raise RunError(
            "a link to a directory that is not searched, or to a file that is "
            "not tracked: " + ", ".join(found.links[:5])
        )
    if stray := found.strays:
        raise RunError(
            "not tracked by git, where hashed code could pick it up (ignored or "
            "untracked): " + ", ".join(stray[:5])
        )


def _gate(
    root: Path,
    loaded: declare.Declarations,
    analysis: str,
    excepted: tuple[Path, ...],
) -> _Locked:
    """What a scored run needs: a filled declaration, a lock that verifies and
    whose commit, in HEAD's history, is on the shared remote, and a clean tree."""
    if loaded.placeholders:
        raise RunError(f"placeholder left to fill: {loaded.placeholders[0]}")
    name, record, commit = lock.current(root, analysis)
    if not lock.pushed(root, name):
        remote = loaded.bench.remote or "<remote>"
        raise RunError(
            f"lock {name} is not on a remote-tracking branch of the declared "
            f"remote as of the last fetch; run git fetch {remote}"
        )
    ignore_dirs = loaded.bench.ignore_dirs
    locked = _Locked(name, record, commit, gitrepo.head(root), ignore_dirs)
    _unmoved(root, locked, excepted)
    changed = sincelock.names(root, record, commit, loaded.bench)
    return dataclasses.replace(locked, changed=tuple(changed))


def _excepted(root: Path, results: Path, locked: _Locked | None) -> tuple[str, ...]:
    """The ignored paths a scored run lets stand. Its own results must be among
    them if they are inside the repository."""
    if not locked:
        return ()
    top = gitrepo.top(root)
    if results.is_relative_to(top.resolve()) and not gitrepo.is_ignored(root, results):
        raise RunError(f"{results} is inside the repository: it must be ignored by git")
    return tuple(gitrepo.ignored(root))


def _version(machine: Machine, job: Job, locked: _Locked | None, directory) -> str:
    """The tool's version output; its files have been checked already."""
    root, tool = machine.root, job.tool
    in_install = installs.version_uses(tool)
    if locked and tool.subject and not in_install:
        return locked.record["subject"]["version"]  # compared by lock.verify
    if not tool.version_cmd:
        return tool.version or "not declared"
    values = values_for(root, job, None, directory)
    argv = argv_for(root, tool.version_cmd, values, job.rules)
    try:
        files = runplan.hashed_files(root, job)
        with mirror.started_in(home(root, tool), files) as cwd:
            env = environment.build(job.passed)
            return protocol.run_version(root, argv, env, cwd, machine.prefix)
    except protocol.ProtocolError as error:
        return f"version_cmd failed: {error}"


def _identity(root: Path, job: Job, locked: _Locked | None) -> dict:
    """The fields of a record that do not depend on the repetition."""
    return {
        "config": job.config.id,
        "tool": job.tool.id,
        "dataset": job.dataset.id,
        "artefact_sha256": artefacts.digest(root, job.tool.artefact),
        "input_sha256": hashing.sha256_file(root / job.input.manifest),
        "threads": job.config.threads,
        "cpus": job.config.cpus,
        "pinned": pinning.of(job.config.cpus)[1],
        "machine": f"{platform.node()} {platform.platform()}",
        "platform": {  # what the export says: no hostname
            "os": platform.system(),
            "release": platform.release(),
            "arch": platform.machine(),
        },
        "cores": os.cpu_count(),
        "page_cache_dropped": False,
        "pilot": locked is None,
        "harnesskit": identity.of_this_package(),
        "protocol_hash": locked.record["protocol"]["hash"] if locked else None,
        "subject_hash": locked.record["subject"]["hash"] if locked else None,
        "lock_commit": locked.commit if locked else None,
    }


def _write_json(path: Path, data: dict) -> None:
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n")


def _order(jobs: tuple[Job, ...]) -> list[tuple[Job, int]]:
    """Every first repetition, then every second, so that drift is shared."""
    most = max(job.config.repetitions for job in jobs)
    return [
        (job, number)
        for number in range(1, most + 1)
        for job in jobs
        if number <= job.config.repetitions
    ]


def _execute(
    state: State,
    jobs: tuple[Job, ...],
    prints: dict,
    locked: _Locked | None,
    excepted_places: tuple[Path, ...],
    watch: beside.Watch,
):
    root = state.machine.root
    versions: dict[str, str] = {}
    records, seen = [], {}
    for position, (job, number) in enumerate(_order(jobs), start=1):
        before = prints[job.config.id]
        if locked:
            _unmoved(root, locked, excepted_places)
        runplan.unchanged(root, job, before)
        started = datetime.datetime.now(datetime.UTC).isoformat()
        name = f"{position:03d}-{job.config.id}-r{number}"
        result, rows = state.one(job, name, before)
        if job.config.id not in versions:  # after prepare, which may install it
            broken = state.work(job)[1]
            versions[job.config.id] = (
                f"not installed: {broken}"
                if broken and installs.uses(job)
                else _version(state.machine, job, locked, state.directory(job))
            )
            state.checker(job, before, state.work(job)[2])()
        watch.after(name)  # after version_cmd too: it may leave a file
        record = _identity(root, job, locked) | result
        record |= {"order": position, "repetition": number, "started": started}
        record |= {"tool_version": versions[job.config.id]}
        record |= isolation.of_run(job, state.machine.network)
        _write_json(state.results / "runs" / name / "record.json", record)
        records.append(record)
        if job.tool.stochastic and job.keep:
            seen.setdefault(job.config.id, []).append({r.sample: r for r in rows})
    for job in jobs:  # once more, before the run is called complete
        state.checker(job, prints[job.config.id], state.work(job)[2])()
    if locked:
        _unmoved(root, locked, excepted_places)
    differs = {key: parsed.differing(value) for key, value in seen.items()}
    return tuple(records), differs


def _machine(
    root: Path, measurer: Measurer | None, bench: Bench, scored: bool
) -> Machine:
    if measurer is None:
        linux = measure_linux.available()
        measurer = (
            measure_linux.SystemdMeasurer() if linux else measure.PortableMeasurer()
        )
    required = scored and bench.require_network_isolation
    prefix, network = measure.isolation(required)
    return Machine(root, measurer, prefix, network)


def _holding(root: Path, locked: _Locked | None):
    """For a scored run: what is imported must be in one of the lock's hashes."""
    if not locked:
        return contextlib.nullcontext()
    files = locked.record["protocol"]["files"]
    code = locked.record["subject"]["repository_code"]
    return held.holding(root, frozenset(files) | frozenset(code))


def _check_inputs(root: Path, jobs: tuple[Job, ...]) -> None:
    """The input data is as its manifest says, before anything is executed."""
    for job in jobs:
        runprepare.published(root, job)
        if not runprepare.converts(job):
            runprepare.source_of(root, job, None)


def _record_run(
    summary: Summary,
    analysis: str,
    pilot: bool,
    locked: _Locked | None,
    launchers: dict,
    environments: dict,
    jobs: tuple[Job, ...],
) -> None:
    _write_json(
        summary.results / "run.json",
        {
            "analysis": analysis,
            "harnesskit": identity.of_this_package(),
            "pilot": pilot,
            "lock": locked.name if locked else None,
            "lock_commit": locked.commit if locked else None,
            "head": locked.head if locked else None,
            "changed_since_lock": list(locked.changed) if locked else None,
            "preparation": list(summary.preparation),
            "launchers": launchers,
            "environment": environments,
            "network": "; ".join(isolation.lines(summary.records)),
            "prepare_network": runplan.prepare_network(jobs),
            "isolated": runplan.isolated_by_kind(
                jobs, all(r["network"] == measure.ISOLATED for r in summary.records)
            ),
            "ignored_and_excepted": list(summary.ignored),
            "unhashed_beside_hashed": summary.beside,
            "stochastic_samples_differing": summary.stochastic,
            "runs": len(summary.records),
            "failed": summary.failed,
            "flagged": summary.flagged,
            "no_call_limit_missing": list(summary.no_limit),
        },
    )


def _import_code(root: Path, jobs: tuple[Job, ...]) -> None:
    """Every parser and mapping of the run, before anything is executed."""
    named = [f for job in jobs for f in (job.tool.parser, job.tree.mapping)]
    try:
        codecheck.import_each(root, named)
    except held.UnheldImport:
        raise
    except Exception as error:  # project code may raise anything on import
        raise RunError(f"cannot import a parser or mapping: {error}") from None


def run(
    root: Path,
    analysis: str,
    results: Path,
    pilot: bool = False,
    measurer: Measurer | None = None,
    install: Path | None = None,
) -> Summary:
    """Run an analysis's configurations; refuses before executing anything."""
    root, results = root.resolve(), results.resolve()
    loaded = declare.load(root)
    problems = declare.for_a_pilot(loaded.problems) if pilot else loaded.problems
    if problems:
        raise RunError(f"hk bench check finds problems, first: {problems[0]}")
    install_root = (install or installs.default_root()).resolve()
    places = (results, install_root)  # the kit's own writing
    try:
        locked = None if pilot else _gate(root, loaded, analysis, places)
        machine = _machine(root, measurer, loaded.bench, locked is not None)
        jobs = runplan.select(root, loaded, analysis, pilot)
        runplan.check_results(root, results, jobs)
        if locked:
            runplan.check_unexplained(root, analysis, results)
        excepted = _excepted(root, results, locked)
        record = locked.record if locked else None
        prints = runplan.preflight(root, jobs, record)
        _check_inputs(root, jobs)
        with _holding(root, locked):
            _import_code(root, jobs)
        for job in jobs:  # refused now, not halfway through
            pinning.of(job.config.cpus)
        if locked:  # runs the subject's version_cmd, everything being checked
            changes = lock.verify(
                root, locked.name, run_version_cmd=True, prefix=machine.prefix
            ).changes
            if changes:
                raise RunError(f"the subject differs: {', '.join(changes)}")
        launchers = runplan.launchers(jobs)
        left = beside.Watch(root, loaded.bench, places)
        results.mkdir(parents=True)
        with tempfile.TemporaryDirectory(prefix="hk-") as scratch:
            watch = partial(_no_strays, root, locked, places) if locked else None
            scratch_dir = Path(scratch).resolve()
            state = State(machine, results, scratch_dir, install_root, record, watch)
            with _holding(root, locked):
                records, differs = _execute(state, jobs, prints, locked, places, left)
    except (lock.LockError, gitrepo.GitError, hashing.HashError, *_EXPECTED) as error:
        raise RunError(str(error)) from None
    no_limit = tuple(j.config.id for j in jobs if j.max_no_call is None)
    preparation = tuple(state.preparation)
    summary = Summary(
        results, records, preparation, differs, excepted, no_limit, left.found()
    )
    environments = runplan.environments(loaded.bench, jobs)
    _record_run(summary, analysis, pilot, locked, launchers, environments, jobs)
    return summary
