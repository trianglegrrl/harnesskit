"""What a scored run requires of the working tree: nothing differs from HEAD,
and nothing git does not track sits where hashed code could pick it up."""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from harnesskit import declare, gitrepo, methodlog
from harnesskit.repocode import IMPORTABLE

LOCK_DIR = "harness/locks"


def unclean(root: Path, commit: str) -> list[str]:
    """What differs from the commit the run began at. A lock not yet committed and method-log entries
    are expected; the current lock's hashes cover what matters in them."""
    top = gitrepo.top(root).resolve()
    prefix = root.relative_to(top).as_posix()
    prefix = "" if prefix == "." else f"{prefix}/"
    found = []
    for status, path in gitrepo.changed_since(top, commit):
        new_lock = status in ("A", "?") and path.startswith(f"{prefix}{LOCK_DIR}/")
        if not (new_lock or path == f"{prefix}{methodlog.LOG_PATH}"):
            found.append(path)
    return found


@dataclass(frozen=True)
class _Pruned:
    """What a walk leaves out: .git, declared directories, and where told,
    directories no import can name. Never one that holds a tracked file."""

    declared: frozenset[Path]
    tracked: frozenset[Path]  # every directory above a tracked file

    def keeps(self, folder: Path) -> bool:
        if folder in self.tracked:
            return True
        return folder.name != ".git" and folder not in self.declared


def _links(here: str, names: list[str]) -> Iterable[Path]:
    """Every link, taken before anything is pruned."""
    return [Path(here, n) for n in names if Path(here, n).is_symlink()]


def _walk(folder: Path, pruned: _Pruned) -> Iterable[Path]:
    """Every file and link below a folder; links are not followed."""
    for here, folders, files in os.walk(folder):
        yield from _links(here, folders)
        yield from (Path(here, name) for name in files)  # links among them
        folders[:] = [n for n in folders if pruned.keeps(Path(here, n))]


def _modules(folder: Path, pruned: _Pruned) -> Iterable[Path]:
    """What Python could import below a folder, packaged or not: source and
    compiled files, and links to folders. A directory whose name is no
    identifier is searched too: it can be put on sys.path."""
    for here, folders, files in os.walk(folder):
        yield from _links(here, folders + files)
        yield from (Path(here, n) for n in files if n.endswith(IMPORTABLE))
        folders[:] = [n for n in folders if pruned.keeps(Path(here, n))]


def _searched(top: Path, target: Path, pruned: _Pruned) -> bool:
    """Whether a link's target is a directory of the repository that is itself
    searched."""
    if not target.is_relative_to(top):
        return False
    here = top
    for part in target.relative_to(top).parts:
        here = here / part
        if not pruned.keeps(here):
            return False
    return True


def _files(folder: Path) -> Iterable[Path]:
    """The files and links directly in a folder."""
    for entry in folder.iterdir() if folder.is_dir() else ():
        if entry.is_symlink() or entry.is_file():
            yield entry


@dataclass(frozen=True)
class Found:
    strays: list[str]  # files that are not in the commit
    links: list[str]  # links that lead to what is not searched or not tracked


def _bad_link(path: Path, top: Path, pruned: _Pruned, files: set[Path]) -> bool:
    """A link must lead to a searched directory of the repository, or to a
    file of it that is tracked or hashed."""
    if not path.is_symlink():
        return False
    target = path.resolve()
    if path.is_dir():
        return not _searched(top, target, pruned)
    return not (target.is_relative_to(top) and target in files)


def search(
    root: Path,
    commit: str,
    hashed: Iterable[str],
    excepted: Iterable[Path],
    ignore_dirs: Iterable[str] = (),
) -> Found:
    """Files not in the commit, ignored or not, where they could change what
    hashed code does.

    A folder that holds a hashed file is searched to any depth. The project
    root and the other folders the kit imports from count for their own files,
    and anywhere in the repository for what could be imported."""
    top = gitrepo.top(root).resolve()
    bases = {root / base for base in declare.SOURCE_DIRS}
    holding = {(root / path).parent for path in hashed} - bases
    hashed = tuple(hashed)
    tracked = {top / name for name in gitrepo.tracked_at(top, commit)}
    above = frozenset(folder for file in tracked for folder in file.parents)
    pruned = _Pruned(frozenset(root / name for name in ignore_dirs), above)
    found = {entry for base in bases for entry in _files(base)}
    found |= {e for folder in holding for e in _walk(folder, pruned)}
    found |= {e for folder in (top, *bases) for e in _modules(folder, pruned)}
    found |= {folder for folder in holding if folder.is_symlink()}
    allowed = tuple(excepted)
    judged = {p for p in found if not any(p.is_relative_to(a) for a in allowed)}
    files = tracked | {(root / path).resolve() for path in hashed}
    links = {p for p in judged if _bad_link(p, top, pruned, files)}
    stray = {
        p
        for p in judged - tracked - links
        if not (p.parent == root / LOCK_DIR and p.suffix == ".json")
    }
    relative = (sorted(os.path.relpath(p, root) for p in s) for s in (stray, links))
    return Found(*relative)


def importable(
    root: Path,
    hashed: Iterable[str],
    excepted: Iterable[Path],
    ignore_dirs: Iterable[str],
) -> list[str]:
    """What HEAD does not have and an import could still pick up, and the links
    that lead where nothing looks: checked before project code is imported."""
    found = search(root, gitrepo.head(root), hashed, excepted, ignore_dirs)
    return found.links + [p for p in found.strays if p.endswith(IMPORTABLE)]
