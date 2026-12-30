"""Files no hash holds that lie beside files a hash does hold.

A tool may leave a cache beside its table, or an index beside an input, and
read it the next time: a first run and a later one are then not alike in time
or memory. Such a file is recorded when a run begins and when one appears, and
warned of. It is never a flag: nothing here says the file was read.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

from harnesskit import gitrepo, hashing
from harnesskit.declare_model import Artefact, Bench


def _listed(manifest: Path, folder: Path) -> Iterator[Path]:
    """A manifest and the files it names; one that cannot be read names none."""
    yield manifest
    try:
        entries = hashing.read_manifest(manifest)
    except (OSError, ValueError, hashing.HashError):
        return
    for entry in entries:
        yield folder / entry.path


def _of(root: Path, item: Artefact) -> Iterator[Path]:
    if item.manifest:
        yield from _listed(root / item.manifest, root / item.path)
    elif not item.manifest_awaited:
        yield root / item.path


def hashed(root: Path, bench: Bench) -> set[Path]:
    """The declared files a lock holds by digest: artefacts, resources, and the
    manifests of datasets and inputs with what they list."""
    found: set[Path] = set()
    for owner in (*bench.tools, *bench.trees, *bench.converters):
        if owner.artefact:
            found.update(_of(root, owner.artefact))
        for resource in owner.resources:
            found.update(_of(root, resource.artefact))
    manifests = [d.manifest for d in bench.datasets]
    manifests += [i.manifest for i in bench.inputs if not i.from_input]
    for rel in manifests:
        if rel:
            found.update(_listed(root / rel, (root / rel).parent))
    return {Path(os.path.normpath(path)) for path in found}


def unhashed(root: Path, bench: Bench, own: tuple[Path, ...]) -> list[str] | None:
    """The entries directly in a folder of a hashed file that git does not
    track and no hash holds; a directory is named with a slash. `own` are the
    places the kit itself writes. None where the project is in no git
    repository: a cache cannot then be told from a source file."""
    top = gitrepo.top(root)
    if top is None:
        return None
    top = top.resolve()
    held = hashed(root, bench)
    known = held | {top / name for name in gitrepo.tracked(top)}
    above = {folder for path in known for folder in path.parents}
    found = []
    for folder in sorted({path.parent for path in held}):
        if not folder.is_dir():
            continue
        for entry in folder.iterdir():
            if entry in known or entry in above or entry.name == ".git":
                continue
            if any(place == entry or place.is_relative_to(entry) for place in own):
                continue
            name = Path(os.path.relpath(entry, root)).as_posix()
            found.append(f"{name}/" if entry.is_dir() else name)
    return sorted(found)


class Watch:
    """What was there when the run began, and what each run left."""

    def __init__(self, root: Path, bench: Bench, own: tuple[Path, ...]):
        self._look = lambda: unhashed(root, bench, own)
        self._start = self._look()
        self._seen = set(self._start or ())
        self._appeared: list[dict] = []

    def after(self, run: str) -> None:
        for path in self._look() or ():
            if path not in self._seen:
                self._seen.add(path)
                self._appeared.append({"path": path, "after_run": run})

    def found(self) -> dict | None:
        if self._start is None:
            return None
        return {"at_start": list(self._start), "appeared": list(self._appeared)}
