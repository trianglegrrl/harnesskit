"""The rows a parser returns, and what is counted in them (SPEC section 4)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

STATUSES = ("call", "no-call", "failed")


class ParsedError(Exception):
    """Rows that cannot be accepted. The message holds no call, and no sample id
    that was not declared: an undeclared one may be another person's."""

    def __init__(self, what: str, of_declared: str = ""):
        super().__init__(f"{what}: {of_declared}" if of_declared else what)


@dataclass(frozen=True)
class Row:
    sample: str
    status: str
    call: str | None


def _fits_one_field(value: str) -> bool:
    """calls.tsv holds a row to a line, its fields apart by tabs; a line is what
    str.splitlines, which reads it back, takes for one."""
    return "\t" not in value and value.splitlines() == [value]


def rows_from(raw: Iterable[object], declared: tuple[str, ...] = ()) -> tuple[Row, ...]:
    """A parser returns (sample id, "call" | "no-call" | "failed", call or None).
    A refused row's sample is named only if it is one of `declared`."""
    rows = []
    for item in raw:
        if not (isinstance(item, (tuple, list)) and len(item) == 3):
            raise ParsedError("parser returned a bad row")
        sample, status, call = item
        called = status == "call" and isinstance(call, str) and call != ""
        if not isinstance(sample, str) or status not in STATUSES:
            raise ParsedError("parser returned a bad row")
        if (status == "call") != called or (status != "call" and call is not None):
            raise ParsedError("parser returned a bad row")
        if not all(_fits_one_field(v) for v in (sample, call) if v):
            of_declared = sample if sample in declared else ""
            raise ParsedError(
                "parser returned a tab or a line break in a row", of_declared
            )
        rows.append(Row(sample, status, call))
    return tuple(rows)


def compare_ids(rows: tuple[Row, ...], samples: tuple[str, ...]) -> None:
    seen = Counter(row.sample for row in rows)
    named = {
        "missing": [s for s in samples if s not in seen],
        "repeated": [s for s in samples if seen[s] > 1],
    }
    found = [f"{k}: {', '.join(v)}" for k, v in named.items() if v]
    if unknown := len(set(seen) - set(samples)):
        found.append(f"{unknown} unknown id(s)")
    if found:
        raise ParsedError("sample ids differ", "; ".join(found))


def counts(rows: tuple[Row, ...]) -> tuple[int, int]:
    """(no calls, failed samples)."""
    seen = Counter(row.status for row in rows)
    return seen["no-call"], seen["failed"]


def flags(
    rows: tuple[Row, ...], max_no_call: float | None, max_failed: float
) -> list[str]:
    """A limit of None (an unscored run with none declared yet) flags nothing."""
    found = []
    for label, count, name, limit in zip(
        ("no-call", "failed"),
        counts(rows),
        ("max_no_call", "max_failed"),
        (max_no_call, max_failed),
    ):
        share = count / len(rows)
        if limit is not None and share > limit:
            found.append(f"{label} share {share:.2f} is over {name} {limit}")
    return found


def differing(repetitions: list[Mapping[str, Row]]) -> int:
    """How many samples are not called the same in every repetition."""
    samples = {name for rows in repetitions for name in rows}
    return sum(len({rows.get(name) for rows in repetitions}) > 1 for name in samples)
