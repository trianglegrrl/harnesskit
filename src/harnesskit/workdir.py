"""The prepared directory `{work}` names: every run reads it, none may change it."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from harnesskit import hashing

Snapshot = dict[str, tuple[tuple[int, ...], str]]


def _entry(path: Path) -> tuple[tuple[int, ...], str]:
    """A stat stamp, and what the entry holds. ctime moves even when size and
    mtime are put back; a directory's moves when a name in it comes or goes."""
    s = path.lstat()
    stamp = (s.st_ino, s.st_mode, s.st_mtime_ns, s.st_ctime_ns)
    if not stat.S_ISDIR(s.st_mode):
        stamp += (s.st_size,)
    if path.is_file():  # through a link, too
        content = hashing.sha256_file(path)
    elif stat.S_ISLNK(s.st_mode):
        content = os.readlink(path)
    else:
        content = ""
    return stamp, content


def taken(folder: Path) -> Snapshot:
    """The directory and everything under it."""
    paths = (folder, *folder.rglob("*"))
    return {path.relative_to(folder).as_posix(): _entry(path) for path in paths}


def changed(folder: Path, before: Snapshot) -> list[str]:
    """The names that appeared, vanished or differ; "." is the folder itself."""
    now = taken(folder)
    return sorted(n for n in before.keys() | now.keys() if before.get(n) != now.get(n))
