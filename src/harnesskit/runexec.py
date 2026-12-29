"""One repetition of one configuration: a batch call, or one per sample."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from harnesskit import held, declare, environment, hashing, mirror, parsed, pinning
from harnesskit.launch import Machine, argv_for, failure, home, launch
from harnesskit.launch import values_for
from harnesskit.measure import Outcome
from harnesskit.runplan import Job, RunError, hashed_files


@dataclass(frozen=True)
class Source:
    """What {input} stands for: one path, or one per sample."""

    batch: Path
    per_sample: dict[str, Path]


@dataclass(frozen=True)
class Repetition:
    commands: tuple[list[str], ...]
    outcomes: tuple[Outcome, ...]
    rows: tuple[parsed.Row, ...]
    reason: str  # "" when the run did not fail; holds no call or unknown id
    cannot_read: bool = False


def parse_output(
    root: Path, parser: str, output: Path, samples: tuple[str, ...] = ()
) -> tuple[parsed.Row, ...]:
    """The project's parser on one output; its failures become ParsedError."""
    module, _, function = parser.partition(":")
    try:
        with declare.importing_from(root):
            raw = list(declare.import_function(module, function)(output))
    except held.UnheldImport:
        raise
    except Exception as error:  # project code may raise anything
        name = type(error).__name__
        # the exception's text is not kept: it may quote the output
        raise parsed.ParsedError(f"parser raised {name}") from None
    return parsed.rows_from(raw, samples)


def _written(output: Path) -> bool:
    if output.is_dir():
        return any(output.iterdir())
    return output.is_file() and output.stat().st_size > 0


@dataclass(frozen=True)
class _Call:
    """One process of a repetition and the output it left."""

    argv: list[str]
    outcome: Outcome
    output: Path
    reason: str
    rejected: bool = False  # the tool could not read the input at all


@dataclass(frozen=True)
class _Step:
    """What every process of one repetition shares."""

    machine: Machine
    job: Job
    cwd: Path
    values: dict
    check: Callable[[], None]  # the hashed files are still as they were
    parser: tuple[str, str]  # its source and that file's sha256 at the start


def _call(step: _Step, source: Path, output: Path, log: Path) -> _Call:
    job = step.job
    kind = job.tool.output or "file"
    if kind == "directory":
        output.mkdir(parents=True)
    values = step.values | {"input": source, "output": output}
    root = step.machine.root
    argv = argv_for(root, job.tool.run, values, job.rules)
    # appended, not with_suffix: a sample id may hold dots
    stdout = output if kind == "stdout" else log.with_name(f"{log.name}.stdout")
    stderr, limit = log.with_name(f"{log.name}.stderr"), job.tool.timeout_s
    pin, _ = pinning.of(job.config.cpus)
    env = environment.build(job.passed)
    outcome = launch(step.machine, argv, step.cwd, stdout, stderr, limit, env, pin)
    step.check()  # before anything parses what it left
    reason = failure(outcome, limit)
    status = outcome.exit_status
    rejected = not outcome.timed_out and status in job.tool.cannot_read_exit
    if rejected:
        reason = f"the tool cannot read this input (exit status {status})"
    if not reason and not _written(output):
        reason = "wrote no output"
    return _Call(argv, outcome, output, reason, rejected)


def _discard(path: Path) -> None:
    """Output that did not parse as declared samples is not kept."""
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


def _parse(step: _Step, output: Path) -> tuple[parsed.Row, ...]:
    """The parser runs inside this process, so its source is hashed in full
    immediately before every call."""
    root, (source, digest) = step.machine.root, step.parser
    if not source or hashing.sha256_file(root / source) != digest:
        raise RunError(f"{source or step.job.tool.parser} changed since the run began")
    return parse_output(root, step.job.tool.parser, output, step.job.samples)


def _batch(step: _Step, source: Source, folder: Path) -> Repetition:
    call = _call(step, source.batch, folder / "output", folder / "log")
    rows, reason = (), call.reason
    if reason:
        _discard(call.output)  # never parsed, so whose ids it holds is unknown
    else:
        try:
            rows = _parse(step, call.output)
            parsed.compare_ids(rows, step.job.samples)
        except parsed.ParsedError as error:
            rows, reason = (), str(error)
            _discard(folder)  # logs too: the tool may have printed the ids
    commands, outcomes = (call.argv,), (call.outcome,)
    return Repetition(commands, outcomes, rows, reason, call.rejected)


def _one_sample(step: _Step, sample: str, call: _Call) -> parsed.Row:
    """A crash makes the sample "failed"; wrong rows fail the run."""
    if call.reason:
        _discard(call.output)
        return parsed.Row(sample, "failed", None)
    rows = _parse(step, call.output)
    parsed.compare_ids(rows, (sample,))
    return rows[0]


def _per_sample(step: _Step, source: Source, folder: Path) -> Repetition:
    (folder / "samples").mkdir()
    (folder / "logs").mkdir()
    calls, rows, reason = [], [], ""
    for sample in step.job.samples:
        output, log = folder / "samples" / sample, folder / "logs" / sample
        calls.append(_call(step, source.per_sample[sample], output, log))
        try:
            rows.append(_one_sample(step, sample, calls[-1]))
        except parsed.ParsedError as error:
            reason = str(error)
            _discard(folder)
            break
    cannot_read = not reason and all(call.rejected for call in calls)
    if cannot_read:
        reason = calls[0].reason
    elif not reason and all(call.reason for call in calls):
        reason = f"every sample failed, the first: {calls[0].reason}"
    return Repetition(
        tuple(c.argv for c in calls),
        tuple(c.outcome for c in calls),
        () if reason else tuple(rows),
        reason,
        cannot_read,
    )


def _drop_logs(folder: Path) -> None:
    """A tool's logs can quote its input, so private data's are not kept."""
    for name in ("log.stdout", "log.stderr", "logs"):
        if (folder / name).exists():
            _discard(folder / name)


def repetition(
    machine: Machine,
    job: Job,
    source: Source,
    work: Path,
    folder: Path,
    check: Callable[[], None],
    directory: Path | None,
    parser: tuple[str, str],
) -> Repetition:
    """Run one repetition with its outputs under `folder`, in a new empty
    working directory: what a tool caches there reaches no other run."""
    folder.mkdir(parents=True)
    run = _per_sample if job.tool.invocation == "per-sample" else _batch
    values = values_for(machine.root, job, work, directory)
    with tempfile.TemporaryDirectory(prefix="hk-run-") as fresh:
        cwd = Path(fresh) / "cwd"
        cwd.mkdir()
        if own := home(machine.root, job.tool):
            cwd = mirror.mirrored(own, hashed_files(machine.root, job), cwd)
        try:
            done = run(_Step(machine, job, cwd, values, check, parser), source, folder)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)  # nothing unchecked is left
            raise
    if not job.dataset.public:
        _drop_logs(folder)
    return done
