"""Turn a declared command into a process: templates, paths, isolation."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from harnesskit import commands, envshim, pipeline
from harnesskit.declare_model import Tool
from harnesskit.measure import Measurer, Outcome
from harnesskit.runplan import Job, RunError

_DAEMONS = ("docker", "podman")  # no launcher, but could be a file's name


@dataclass(frozen=True)
class Machine:
    root: Path
    measurer: Measurer
    prefix: tuple[str, ...]
    network: str


def values_for(
    root: Path, job: Job, work: Path | None = None, install: Path | None = None
) -> dict[str, object]:
    """The templates every command of a job may use."""
    owners = (job.tool, job.tree)
    resources = {
        f"resource:{r.id}": root / r.artefact.path for o in owners for r in o.resources
    }
    return {
        **job.config.values,
        **resources,
        "artefact": root / job.tool.artefact.path,
        "artefact_dir": pipeline.artefact_dir(root, job.tool.artefact),
        "tree": root / job.tree.artefact.path,
        "threads": job.config.threads,
        "cpus": job.config.cpus,
        "work": work,
        "install": install,
    }


def home(root: Path, tool: Tool) -> Path | None:
    """The directory a tool asks to start from, if not its work directory."""
    if tool.cwd != "{artefact_dir}":
        return None
    return pipeline.artefact_dir(root, tool.artefact)


def argv_for(
    root: Path,
    command: tuple[str, ...],
    values: Mapping[str, object],
    rules: pipeline.Rules,
) -> list[str]:
    """The argv of a command that may be executed, as pipeline built it."""
    try:
        built = pipeline.build(root, command, values, rules, commands.launcher)
    except commands.LauncherError as error:
        raise RunError(f"nothing run: {error}") from None
    if built.problems:
        raise RunError(f"nothing run: {built.problems[0]}")
    return list(built.argv)


def launch(
    machine: Machine,
    argv: list[str],
    cwd: Path,
    stdout: Path,
    stderr: Path,
    timeout_s: float,
    env: Mapping[str, str],
    pin: tuple[str, ...] = (),
) -> Outcome:
    """One measured child, with no network where that can be arranged. The
    helpers around it have hk's environment and `env`; the shim that starts the
    child leaves it `env` alone. Values travel in environments, never in argv."""
    if Path(argv[0]).name in _DAEMONS:
        reason = f"{argv[0]}: a tool behind a Docker daemon cannot be measured"
        return Outcome(None, False, 0.0, 0.0, None, False, "none", reason)
    keep = [part for name in sorted(env) for part in ("--keep", name)]
    shim = [sys.executable, "-I", "-S", envshim.__file__, *keep, "--"]
    command = [*machine.prefix, *pin, *shim, *argv]
    helpers = {**os.environ, **env}
    if "LC_CTYPE" in env:  # see envshim
        helpers[envshim.ASIDE + "LC_CTYPE"] = env["LC_CTYPE"]
    return machine.measurer.measure(command, cwd, helpers, stdout, stderr, timeout_s)


def failure(outcome: Outcome, timeout_s: float) -> str:
    """Why the process itself failed, or ""."""
    if outcome.error:
        return f"could not run: {outcome.error}"
    if outcome.timed_out:
        return f"timed out after {timeout_s} s"
    if outcome.exit_status != 0:
        return f"exit status {outcome.exit_status}"
    return ""
