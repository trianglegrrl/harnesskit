"""Holding a measured process to N CPUs, where that can be done."""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Callable

NOT_PINNED = "not pinned"


class PinningError(Exception):
    """The machine cannot give a configuration the CPUs it declares."""


def of(
    cpus: int | None,
    platform: str = sys.platform,
    which: Callable[[str], str | None] = shutil.which,
    affinity: Callable[[int], set[int]] | None = getattr(os, "sched_getaffinity", None),
) -> tuple[tuple[str, ...], str]:
    """The command prefix that pins, and what the record says of it."""
    taskset = which("taskset") if platform == "linux" else None
    if not (cpus and taskset and affinity):
        return (), NOT_PINNED
    usable = sorted(affinity(0))
    if len(usable) < cpus:
        raise PinningError(f"a config asks for {cpus} cpus, {len(usable)} usable")
    held = ",".join(str(n) for n in usable[:cpus])
    return (taskset, "-c", held), held
