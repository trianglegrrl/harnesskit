"""The tracked files of the repository that Python can import, each of which a
lock holds in one of its two hashes: the protocol's, for the directories the
project names in `protocol_code` and whatever the declarations name; else the
subject's. So no import reaches code that no hash holds. A project may list
code as no part of its subject (`not_subject_code`): that is in neither hash,
is named in the lock, and is refused to scoring like any file no hash holds."""

from __future__ import annotations

import os
from collections.abc import Container
from pathlib import Path

from harnesskit import artefacts, gitrepo, hashing, templates
from harnesskit.declare_model import Bench

IMPORTABLE = (".py", ".pyc", ".pyd", ".so")


def tracked(root: Path) -> list[str]:
    """Those git tracks anywhere in the repository, relative to the project: a
    tracked file is hashed wherever it is, `ignore_dirs` included. `root` must
    be resolved."""
    top = gitrepo.top(root)
    if top is None:
        raise gitrepo.GitError(f"{root}: not a git repository")
    top = top.resolve()
    return sorted(
        Path(os.path.relpath(top / name, root)).as_posix()
        for name in gitrepo.tracked(top)
        if name.endswith(IMPORTABLE)
    )


def _hashes(root: Path, names: list[str]) -> dict[str, str]:
    return {
        name: hashing.sha256_file(root / name)
        if (root / name).is_file()
        else artefacts.MISSING
        for name in names
    }


def protocol_code(root: Path, bench: Bench) -> dict[str, str]:
    """Those below the directories of `protocol_code`."""
    folders = [root / name for name in bench.protocol_code]
    names = [
        name
        for name in tracked(root)
        if any((root / name).is_relative_to(folder) for folder in folders)
    ]
    return _hashes(root, names)


def _listed(bench: Bench, name: str) -> bool:
    """Whether the project declares the file to be no part of its subject."""
    return templates.within(name, bench.not_subject_code)


def is_left_out(bench: Bench, name: str, held: Container[str]) -> bool:
    """Whether a file is code the project left out of both hashes: listed, of
    an importable suffix, and not held by the protocol. Nothing else below a
    listed directory is left out."""
    return name.endswith(IMPORTABLE) and name not in held and _listed(bench, name)


def subject_code(root: Path, bench: Bench, held: Container[str]) -> dict[str, str]:
    """Every other one: what the protocol does not hold is the subject's,
    unless the project lists it in `not_subject_code`."""
    names = [n for n in tracked(root) if n not in held and not _listed(bench, n)]
    return _hashes(root, names)


def unmatched(root: Path, bench: Bench) -> list[str]:
    """The listed paths that match no tracked code file: misspelt, in the wrong
    case, or with no code below. Such a path would leave nothing out."""
    names = tracked(root)
    return [
        path
        for path in bench.not_subject_code
        if not any(templates.within(name, (path,)) for name in names)
    ]


def left_out(root: Path, bench: Bench, held: Container[str]) -> list[str]:
    """The tracked code in neither hash: listed, and not held by the protocol."""
    return [n for n in tracked(root) if is_left_out(bench, n, held)]
