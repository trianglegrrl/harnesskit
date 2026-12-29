"""SHA-256 of files, manifests and sets of files."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

_CHUNK = 1024 * 1024
_LINE = re.compile(r"([0-9a-f]{64})  (\S.*)")


class HashError(Exception):
    """A file could not be hashed or a manifest is malformed."""


@dataclass(frozen=True)
class ManifestEntry:
    sha256: str
    path: str


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def hash_data(data: object) -> str:
    """Hash plain data in a canonical JSON form."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_manifest(path: Path) -> tuple[ManifestEntry, ...]:
    """Read `<sha256>  <relative path>` lines."""
    entries: list[ManifestEntry] = []
    seen: set[str] = set()
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        match = _LINE.fullmatch(line)
        named = PurePosixPath(match[2]) if match else None
        if not match or named.is_absolute() or ".." in named.parts:
            raise HashError(
                f"{path}: line {number} is not '<sha256>  <relative path>' "
                "(sha256sum format, no '..')"
            )
        if match[2] in seen:
            raise HashError(f"{path}: line {number}: {match[2]} is listed twice")
        seen.add(match[2])
        entries.append(ManifestEntry(sha256=match[1], path=match[2]))
    if not entries:
        raise HashError(f"{path}: the manifest lists no files")
    return tuple(entries)


def verify_manifest(manifest: Path) -> list[str]:
    """Compare a manifest with the files beside it; return what differs."""
    problems = []
    for entry in read_manifest(manifest):
        target = manifest.parent / entry.path
        if not target.is_file():
            problems.append(f"{entry.path}: missing")
        elif sha256_file(target) != entry.sha256:
            problems.append(f"{entry.path}: changed")
    return problems


def hash_files(root: Path, paths: Iterable[str]) -> str:
    """One hash over files (relative to root), taken in sorted path order."""
    names = sorted({PurePosixPath(path).as_posix() for path in paths})
    return hash_data([[name, sha256_file(root / name)] for name in names])
