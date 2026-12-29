"""The verified files of a tool, and a working directory that holds only them."""

from __future__ import annotations

import contextlib
import os
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path

from harnesskit import hashing
from harnesskit.declare_model import Artefact


def listed(root: Path, artefact: Artefact) -> list[Path]:
    """The files a declared hash covers: the file, or those of its manifest."""
    if not artefact.manifest:
        return [root / artefact.path]
    manifest = root / artefact.manifest
    entries = hashing.read_manifest(manifest) if manifest.is_file() else ()
    return [root / artefact.path / entry.path for entry in entries]


def verified(root: Path, items: Iterable[Artefact], hashed: Iterable[str]) -> set[Path]:
    """Every file under one of these declared hashes, or named as hashed."""
    found = {path for item in items for path in listed(root, item)}
    return found | {root / path for path in hashed if (root / path).is_file()}


def mirrored(own: Path, files: Iterable[Path], parent: Path) -> Path:
    """A new directory under parent that links to the verified files of `own`,
    and to nothing else that lies beside them. Its folders are its own."""
    made = Path(tempfile.mkdtemp(prefix="hk-cwd-", dir=parent))
    own = Path(os.path.normpath(own))
    for file in files:
        if ".." in file.parts:  # before anything is made of it
            raise hashing.HashError(f"{file}: a path with '..' is not mirrored")
        if file.is_relative_to(own):
            link = made / file.relative_to(own)
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(file)
    return made


@contextlib.contextmanager
def started_in(own: Path | None, files: Iterable[Path]) -> Iterator[Path | None]:
    """The mirror a command outside a run starts in, if it asks for one."""
    if own is None:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="hk-") as scratch:
        yield mirrored(own, files, Path(scratch))
