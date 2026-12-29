"""A cheap look between samples: a full check is made only if a stat moved."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path


def _stamp(path: Path) -> tuple[int, ...] | None:
    """ctime moves even when size and mtime are put back."""
    try:
        s = path.stat()
    except OSError:
        return None
    return s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def between(
    full: Callable[[], None], always: Callable[[], None], paths: Iterable[Path]
) -> Callable[[], None]:
    """`always` every time; `full` when a stat differs. Call this just after a
    full check."""
    watched = tuple(paths)
    seen = [_stamp(path) for path in watched]

    def check() -> None:
        always()
        now = [_stamp(path) for path in watched]
        if now != seen:
            full()
            seen[:] = now

    return check
