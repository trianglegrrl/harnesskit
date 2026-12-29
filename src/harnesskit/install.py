"""`{install}`: a directory per artefact hash that the kit makes, fills by
running `prepare` once, records and never removes (SPEC section 1)."""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

from harnesskit import artefacts, commands, hashing, pipeline, templates

TEMPLATE = "{install}"


class InstallError(Exception):
    """An install directory is not as it was when it was prepared."""


def default_root() -> Path:
    cache = os.environ.get("XDG_CACHE_HOME")
    base = Path(cache) if cache else Path.home() / ".cache"
    return base / "harnesskit" / "install"


def named_in(*commands: Iterable[str]) -> bool:
    return any(TEMPLATE in token for command in commands for token in command)


def version_uses(tool) -> bool:
    """Whether what version_cmd is given needs the tool installed."""
    return named_in(tool.version_cmd)


def uses(job) -> bool:
    tool = job.tool
    return version_uses(tool) or named_in(tool.run, tool.prepare, job.config.prepare)


def key(root: Path, job, cut: bool) -> str:
    """The artefact's hash, and what preparing from it involves: the command,
    the files of the repository it names and everything with a declared hash
    that it could reach. A config's values, tree, threads and cpus count only
    when the config has its own prepare, the numbers only if it names them: the
    tool's may name none of these. `cut` says this machine cuts the network:
    with the tool's `prepare_network` it decides whether prepare ran with it
    cut, and a reused install must be true to the run that reuses it."""
    command = job.config.prepare or job.tool.prepare
    values = commands.declared_values(root, job.tool, job.tree, job.config)
    named = pipeline.paths(root, command, values)
    own = bool(job.config.prepare)
    owners = (job.tool, job.tree) if own else (job.tool,)
    items = [o.artefact for o in owners]
    items += [r.artefact for r in commands.resources(*owners)]
    held = [Path(a.path).as_posix() for a in items]
    for path in named:
        if (root / path).is_dir() and not templates.within(path, held):
            raise InstallError(
                f"prepare names the directory {path}, which nothing with a "
                "declared digest holds"
            )
    how = {
        "declared": {a.path: artefacts.digest(root, a) for a in items},
        "command": list(command),
        "network_cut": cut and not job.tool.prepare_network,
        "values": {k: str(v) for k, v in job.config.values.items() if own},
        "given": {
            name: getattr(job.config, name)
            for name in ("threads", "cpus")
            if own and any(f"{{{name}}}" in token for token in command)
        },
        "files": {
            p: hashing.sha256_file(root / p) for p in named if (root / p).is_file()
        },
    }
    artefact = artefacts.declared(root, job.tool.artefact)
    return f"{artefact[:16]}-{hashing.hash_data(how)[:12]}"


def _link(directory: Path, path: Path) -> dict[str, str]:
    """What stands for a link: its text and, for a file, what it leads to, so
    that replacing that shows even when it is outside the directory."""
    text, target = os.readlink(path), path.resolve()
    if target.is_dir():
        if not target.is_relative_to(directory.resolve()):
            rel = path.relative_to(directory).as_posix()
            raise InstallError(
                f"{directory}: {rel}: a link to a directory outside the install"
            )
        return {"link": text}  # what is in it is listed by itself
    found = hashing.sha256_file(target) if target.is_file() else "missing"
    return {"link": text, "sha256": found}


def manifest(directory: Path) -> str:
    """Every file and link in the directory, one `hash  path` line each."""
    lines = []
    for folder, folders, files in os.walk(directory, followlinks=False):
        links = [n for n in folders if os.path.islink(os.path.join(folder, n))]
        for name in (*files, *links):
            path = Path(folder, name)
            rel = path.relative_to(directory).as_posix()
            if path.is_symlink():
                digest = hashing.hash_data(_link(directory, path))
            else:
                digest = hashing.sha256_file(path)
            lines.append(f"{digest}  {rel}")
    return "".join(f"{line}\n" for line in sorted(lines, key=lambda x: x[66:]))


def set_aside(directory: Path) -> None:
    """Keep, but out of the way, what an unfinished or failed install left."""
    number = 1
    while (spare := directory.with_name(f"{directory.name}.failed-{number}")).exists():
        number += 1
    directory.rename(spare)


def verify(directory: Path, expected: str) -> None:
    again = f"remove {directory} and {directory}.json to prepare it again"
    try:
        found = manifest(directory)
    except InstallError as error:
        raise InstallError(f"{error}; nothing run; {again}") from None
    if found != expected:
        raise InstallError(
            f"{directory}: installed files changed since prepare, or a file "
            f"they link to did; nothing run; {again}"
        )
