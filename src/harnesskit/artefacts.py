"""An artefact is one file with a sha256, or a directory with a manifest."""

from __future__ import annotations

import os
from pathlib import Path

from harnesskit import hashing
from harnesskit.declare_model import Artefact

MISSING = "missing"
DIFFERS = "differs"


def declared(root: Path, artefact: Artefact) -> str:
    """The hash that stands for what was declared."""
    if not artefact.manifest:
        return artefact.sha256
    manifest = root / artefact.manifest
    return hashing.sha256_file(manifest) if manifest.is_file() else MISSING


def _unlisted(directory: Path, listed: set[str]) -> list[str]:
    """Files and links the manifest does not name; links are not followed."""
    found = []
    for folder, folders, files in os.walk(directory, followlinks=False):
        links = [name for name in folders if os.path.islink(os.path.join(folder, name))]
        for name in (*files, *links):
            rel = Path(folder, name).relative_to(directory).as_posix()
            if rel not in listed:
                found.append(rel)
    return sorted(found)


def _directory_problems(root: Path, artefact: Artefact) -> list[str]:
    directory, manifest = root / artefact.path, root / artefact.manifest
    if not directory.is_dir():
        return [f"{artefact.path}: missing"]
    if not manifest.is_file():
        return [f"{artefact.manifest}: missing"]
    problems, listed = [], set()
    for entry in hashing.read_manifest(manifest):
        listed.add(entry.path)
        target = directory / entry.path
        if not target.is_file():
            problems.append(f"{artefact.path}/{entry.path}: missing")
        elif hashing.sha256_file(target) != entry.sha256:
            problems.append(f"{artefact.path}/{entry.path}: changed")
    extra = _unlisted(directory, listed)
    return problems + [f"{artefact.path}/{n}: not in the manifest" for n in extra]


def problems(root: Path, artefact: Artefact) -> list[str]:
    """How the disk differs from the declaration."""
    if artefact.manifest:
        return _directory_problems(root, artefact)
    path = root / artefact.path
    if not path.is_file():
        return [f"{artefact.path}: missing"]
    if hashing.sha256_file(path) != artefact.sha256:
        return [f"{artefact.path}: changed"]
    return []


def digest(root: Path, artefact: Artefact) -> str:
    """The hash of what is on disk now."""
    if not artefact.manifest:
        path = root / artefact.path
        return hashing.sha256_file(path) if path.is_file() else MISSING
    if not (root / artefact.path).is_dir():
        return MISSING
    return DIFFERS if problems(root, artefact) else declared(root, artefact)
