"""The ids that become file names: run and work directories, inputs, locks and
the output and logs of each sample. One rule, for every kind of id."""

from __future__ import annotations

import re
from pathlib import Path

_PLAIN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}")
_RULE = "letters, digits, '.', '_' and '-', not starting with '.' or '-', at most 100"


def problem(name: str) -> str:
    """Why this id cannot be part of a file name, or ""."""
    if _PLAIN.fullmatch(name):
        return ""
    return f"'{name}' cannot be a file name: use {_RULE}"


def sample_ids(path: Path) -> tuple[str, ...]:
    """The lines of a sample list, read as every reader of one reads them."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return tuple(line.strip() for line in lines if line.strip())
