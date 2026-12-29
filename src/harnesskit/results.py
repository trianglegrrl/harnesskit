"""Read a results directory written by `hk bench run`."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from harnesskit import hashing, parsed


class ResultsError(Exception):
    """A results directory cannot be used."""


@dataclass(frozen=True)
class RunResult:
    name: str
    record: Mapping[str, object]
    rows: Mapping[str, parsed.Row]
    out: Path  # where the tool's own output was kept

    @property
    def config(self) -> str:
        return str(self.record["config"])


@dataclass(frozen=True)
class Results:
    path: Path
    meta: Mapping[str, object]
    runs: tuple[RunResult, ...]


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ResultsError(f"{path}: not found; not the results of a run") from None
    except ValueError as error:
        raise ResultsError(f"{path}: not readable: {error}") from None


def _calls(folder: Path, record: dict) -> dict[str, parsed.Row]:
    path = folder / "calls.tsv"
    expected = record.get("calls_sha256")
    if expected is None:
        return {}
    if not path.is_file() or hashing.sha256_file(path) != expected:
        raise ResultsError(f"calls.tsv of {folder.name} was changed or removed")
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        sample, status, call = line.split("\t")
        rows[sample] = parsed.Row(sample, status, call or None)
    return rows


def load(path: Path) -> Results:
    """The finished results of a scored run; a pilot's are refused."""
    meta = _json(path / "run.json")
    if meta.get("pilot") is not False:
        raise ResultsError(f"{path}: pilot results are never scored or exported")
    runs = []
    for folder in sorted((path / "runs").iterdir()):
        record = _json(folder / "record.json")
        if record.get("pilot") is not False:
            raise ResultsError(f"{folder.name}: a pilot run among the results")
        out = folder / "out"
        runs.append(RunResult(folder.name, record, _calls(folder, record), out))
    if len(runs) != meta.get("runs"):
        raise ResultsError(f"{path}: runs are missing or added since the run ended")
    return Results(path, meta, tuple(runs))
