"""Templates in commands."""

from __future__ import annotations

import re
from collections.abc import Iterable

RESERVED = ("artefact", "input", "output", "tree", "threads", "work", "install")
RESERVED += ("cpus", "artefact_dir")
PATTERN = re.compile(r"\{([A-Za-z_][A-Za-z0-9_.-]*(?::[^{}]*)?)\}")


def names(token: str) -> list[str]:
    return PATTERN.findall(token)


def within(path: str, declared: Iterable[str]) -> bool:
    """Whether a relative path is one of these, or inside one of them."""
    return any(path == a or path.startswith(f"{a}/") for a in declared)
