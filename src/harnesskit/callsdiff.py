"""Compare two call tables by sample (SPEC section 8)."""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

_DELIMITERS = {".tsv": "\t", ".csv": ","}


class CallsDiffError(Exception):
    """A table is malformed or the two do not list the same samples."""


@dataclass(frozen=True)
class Table:
    columns: tuple[str, ...]
    rows: Mapping[str, Mapping[str, str]]


@dataclass(frozen=True)
class Change:
    old: tuple[str, ...]
    new: tuple[str, ...]


@dataclass(frozen=True)
class Diff:
    columns: tuple[str, ...]
    total: int
    changes: tuple[Change, ...]


@dataclass(frozen=True)
class Expectation:
    """How the moved rows differ from the rows meant to move."""

    unexpected: tuple[str, ...]
    unmoved: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not (self.unexpected or self.unmoved)


def read_expected(path: Path) -> tuple[str, ...]:
    """One key per line; blank lines and lines starting with '#' are skipped."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        raise CallsDiffError(f"{path}: not found") from None
    keys: dict[str, None] = {}
    for line in lines:
        if not line.strip() or line.startswith("#"):
            continue
        if line.strip() in keys:
            raise CallsDiffError(f"{path}: '{line.strip()}' twice")
        keys[line.strip()] = None
    return tuple(keys)


def compare_expected(result: Diff, expected: tuple[str, ...]) -> Expectation:
    moved = [change.old[0] for change in result.changes]
    wanted, seen = set(expected), set(moved)
    return Expectation(
        unexpected=tuple(key for key in moved if key not in wanted),
        unmoved=tuple(key for key in expected if key not in seen),
    )


def expected_report(outcome: Expectation) -> list[str]:
    if outcome.ok:
        return ["the moved rows are the expected ones"]
    return [
        *(f"moved but not expected: {key}" for key in outcome.unexpected),
        *(f"expected but not moved: {key}" for key in outcome.unmoved),
    ]


def _records(path: Path) -> list[tuple[int, list[str]]]:
    delimiter = _DELIMITERS.get(path.suffix.lower())
    if delimiter is None:
        raise CallsDiffError(f"{path}: the name must end in .tsv or .csv")
    quoting = csv.QUOTE_MINIMAL if delimiter == "," else csv.QUOTE_NONE
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            reader = csv.reader(
                handle, delimiter=delimiter, quoting=quoting, strict=True
            )
            return [(reader.line_num, row) for row in reader if row]
    except FileNotFoundError:
        raise CallsDiffError(f"{path}: not found") from None
    except (csv.Error, UnicodeDecodeError) as error:
        raise CallsDiffError(f"{path}: not a readable table: {error}") from None


def read_table(path: Path, key: str) -> Table:
    records = _records(path)
    if not records:
        raise CallsDiffError(f"{path}: no header row")
    header = records[0][1]
    columns = (header[0].removeprefix("\ufeff"), *header[1:])
    if len(set(columns)) != len(columns):
        raise CallsDiffError(f"{path}: the header repeats a column name")
    if key not in columns:
        raise CallsDiffError(f"{path}: no key column '{key}'")
    rows: dict[str, Mapping[str, str]] = {}
    for line, fields in records[1:]:
        if len(fields) != len(columns):
            raise CallsDiffError(
                f"{path}: line {line} has {len(fields)} fields, not {len(columns)}"
            )
        row = MappingProxyType(dict(zip(columns, fields)))
        if not row[key]:
            raise CallsDiffError(f"{path}: line {line} has an empty key")
        if row[key] in rows:
            raise CallsDiffError(f"{path}: '{row[key]}' twice")
        rows[row[key]] = row
    return Table(columns=columns, rows=MappingProxyType(rows))


def _compared(old: Table, new: Table, key: str, ignore: set[str]) -> tuple[str, ...]:
    if key in ignore:
        raise CallsDiffError(f"the key column '{key}' cannot be ignored")
    for name in sorted(ignore - set(old.columns) - set(new.columns)):
        raise CallsDiffError(f"ignored column '{name}' is in neither table")
    before, after = set(old.columns) - ignore, set(new.columns) - ignore
    if before != after:
        raise CallsDiffError(f"columns differ: {', '.join(sorted(before ^ after))}")
    return (key, *(c for c in old.columns if c != key and c not in ignore))


def _same_samples(old: Table, new: Table) -> None:
    gone = [name for name in old.rows if name not in new.rows]
    added = [name for name in new.rows if name not in old.rows]
    if gone or added:
        raise CallsDiffError(
            f"samples differ: {', '.join(gone) or 'none'} only in old; "
            f"{', '.join(added) or 'none'} only in new"
        )


def diff(old: Path, new: Path, key: str, ignore: Iterable[str] = ()) -> Diff:
    first, second = read_table(old, key), read_table(new, key)
    columns = _compared(first, second, key, set(ignore))
    _same_samples(first, second)
    pairs = (
        Change(
            old=tuple(row[c] for c in columns),
            new=tuple(second.rows[name][c] for c in columns),
        )
        for name, row in first.rows.items()
    )
    changes = tuple(change for change in pairs if change.old != change.new)
    return Diff(columns=columns, total=len(first.rows), changes=changes)


def report(result: Diff) -> list[str]:
    lines = [f"{result.total} calls, {len(result.changes)} differ"]
    if result.changes:
        lines.append("  " + "\t".join(result.columns))
    for change in result.changes:
        lines += ["- " + "\t".join(change.old), "+ " + "\t".join(change.new)]
    return lines
