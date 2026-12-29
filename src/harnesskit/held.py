"""Which of the project's modules were imported while numbers were made, and
that one of the lock's hashes holds each.

The hashing is the control. This is a record, and a last check for code the
stray search does not look for (below `ignore_dirs`): not a boundary. It sees
the modules in sys.modules when an import context ends, not a file loaded by
path or run with exec, nor a module that hides where it came from."""

from __future__ import annotations

import site
import sys
import sysconfig
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path


class UnheldImport(Exception):
    """A module of the project was imported that no hash holds."""


@dataclass(frozen=True)
class _Holding:
    root: Path
    files: frozenset[str]
    seen: set[str]  # filled as import contexts end


_HOLDING: ContextVar[_Holding | None] = ContextVar("holding", default=None)


@contextmanager
def holding(root: Path, files: frozenset[str]) -> Iterator[set[str]]:
    """Within this, project modules must be among `files`, paths relative to
    the root. Gives the set of those that were imported."""
    current = _Holding(root.resolve(), files, set())
    token = _HOLDING.set(current)
    try:
        yield current.seen
    finally:
        _HOLDING.reset(token)


def _interpreter() -> list[Path]:
    """Where the running interpreter keeps its own and its installed modules."""
    paths = sysconfig.get_paths()
    found = [paths[k] for k in ("stdlib", "platstdlib", "purelib", "platlib")]
    found += [*site.getsitepackages(), site.getusersitepackages()]
    return [Path(p).resolve() for p in found]


def _below(root: Path) -> dict[str, str]:
    """The loaded modules whose file is under the root, path to module name."""
    theirs = [own for own in _interpreter() if not root.is_relative_to(own)]
    found = {}
    for name, module in list(sys.modules.items()):
        spec = getattr(module, "__spec__", None)
        for origin in (getattr(spec, "origin", None), getattr(module, "__file__", "")):
            if not origin or origin in ("built-in", "frozen", "namespace"):
                continue
            path = Path(origin).resolve()
            if not path.is_relative_to(root):
                continue
            if not any(path.is_relative_to(own) for own in theirs):
                found[path.relative_to(root).as_posix()] = name
    return found


def _unheld(files: frozenset[str], found: dict[str, str]) -> None:
    if missing := sorted(set(found) - files):
        named = f"{missing[0]} (module {found[missing[0]]})"
        raise UnheldImport(f"{named} was imported and is in neither hash of the lock")


def check() -> None:
    """At the end of an import context, while its modules are still loaded."""
    if current := _HOLDING.get():
        found = _below(current.root)
        current.seen.update(found)
        _unheld(current.files, found)
