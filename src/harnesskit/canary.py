"""The two checks that must behave before anything is scored (section 5)."""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

from harnesskit import cells, parsed, runexec
from harnesskit.results import RunResult


class CanaryError(Exception):
    """A canary did not behave: the scoring cannot be trusted."""


def _truncate(path: Path) -> None:
    files = [p for p in path.rglob("*") if p.is_file()] if path.is_dir() else [path]
    for file in files:
        data = file.read_bytes()
        file.write_bytes(data[: len(data) // 2])


def truncated_output(
    root: Path, parser: str, run: RunResult, samples: tuple[str, ...]
) -> None:
    """A batch output cut in half must not parse as a complete one; a sample's
    output removed must not parse as anything but failed."""
    output = run.out / "output"
    with tempfile.TemporaryDirectory(prefix="hk-canary-") as scratch:
        if output.exists():
            _half(root, parser, run, output, Path(scratch), samples)
        else:
            first = sorted((run.out / "samples").iterdir())[0]
            _removed(root, parser, run, first, Path(scratch))


def _half(
    root: Path,
    parser: str,
    run: RunResult,
    output: Path,
    scratch: Path,
    samples: tuple[str, ...],
) -> None:
    copy = scratch / output.name
    if output.is_dir():
        shutil.copytree(output, copy)
    else:
        shutil.copy(output, copy)
    _truncate(copy)
    try:
        parsed.compare_ids(runexec.parse_output(root, parser, copy), samples)
    except parsed.ParsedError:
        return
    raise CanaryError(f"truncated output of {run.name} still parses with {parser}")


def _removed(
    root: Path, parser: str, run: RunResult, output: Path, scratch: Path
) -> None:
    gone = scratch / output.name
    if output.is_dir():
        gone.mkdir()  # the directory is the tool's; what was in it is removed
    try:
        rows = runexec.parse_output(root, parser, gone)
    except parsed.ParsedError:
        return
    if any(row.status != "failed" for row in rows):
        raise CanaryError(
            f"removed output of {run.name}, sample {output.name}, is not a "
            f"failure with {parser}"
        )


def shuffled(what: str, units: list[Mapping[str, cells.Unit]], floor: float) -> dict:
    """Shuffled labels or partners must be seen to conflict. Returns what was
    seen: the conflicts among the units that could be compared."""
    relations = [u.relation for found in units for u in found.values()]
    compared = [r for r in relations if r not in cells.NOT_COMPARED]
    conflicts = compared.count("conflict")
    share = conflicts / len(compared) if compared else 0.0
    if share <= floor:
        raise CanaryError(
            f"shuffled {what}: conflict share {share:.2f} is not above the "
            f"declared floor {floor}"
        )
    return {
        "conflict_share": share,
        "conflicts": conflicts,
        "compared": len(compared),
        "floor": floor,
    }
