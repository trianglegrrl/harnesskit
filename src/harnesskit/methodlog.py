"""Parse and check METHOD_LOG.md (SPEC section 7)."""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from harnesskit import declare, ids

LOG_PATH = "METHOD_LOG.md"
FIELDS = (
    "Analysis",
    "Plan",
    "Now",
    "Reason",
    "Known before the change",
    "Truth",
    "Pass mark",
    "After a result",
)
# optional: an entry with it says why runs were flagged, and no lock holds it
EXPLAINS = "Explains"
# optional: truths an earlier entry of the analysis named, and this one takes away
DROPS = "Drops truth"
# <nnn>-<config>-r<k>, as the runner names a run
_RUN = re.compile(r"(?:00[1-9]|0[1-9]\d|[1-9]\d{2,})-(.+)-r[1-9]\d*")
_HEADING = re.compile(r"## (\d+)\. (.*\S) \((\d{4}-\d{2}-\d{2})\)\s*")
_FIELD = re.compile(r"\*\*([^*]+?):\*\*(.*)")


class MethodLogError(Exception):
    """The method log cannot be read."""


@dataclass(frozen=True)
class Entry:
    number: int
    title: str
    date: str
    fields: Mapping[str, str]
    repeated: tuple[str, ...]
    text: str


def _lines(text: str) -> Iterator[tuple[int, str, bool]]:
    """Each line, and whether it is inside a code fence."""
    fenced = False
    for number, line in enumerate(text.splitlines(), start=1):
        fence = line.lstrip().startswith("```")
        yield number, line, fenced or fence
        fenced ^= fence


def _blocks(text: str) -> list[tuple[int, list[tuple[str, bool]]]]:
    """Split at `## ` headings; text before the first one is ignored."""
    blocks: list[tuple[int, list[tuple[str, bool]]]] = []
    for number, line, fenced in _lines(text):
        if line.startswith("## ") and not fenced:
            blocks.append((number, []))
        if blocks:
            blocks[-1][1].append((line, fenced))
    return blocks


def _entry(line_number: int, lines: list[tuple[str, bool]]) -> Entry:
    heading = _HEADING.fullmatch(lines[0][0])
    if not heading:
        raise MethodLogError(
            f"line {line_number}: not an entry heading "
            "('## <number>. <title> (YYYY-MM-DD)')"
        )
    values: dict[str, list[str]] = {}
    repeated: list[str] = []
    current: list[str] | None = None
    for line, fenced in lines[1:]:
        match = None if fenced else _FIELD.match(line)
        if match:
            if match[1] in values:
                repeated.append(match[1])
            current = values[match[1]] = [match[2]]
        elif current is not None:
            current.append(line)
    return Entry(
        number=int(heading[1]),
        title=heading[2],
        date=heading[3],
        fields=MappingProxyType({k: "\n".join(v).strip() for k, v in values.items()}),
        repeated=tuple(repeated),
        text="\n".join(line for line, _ in lines).rstrip() + "\n",
    )


def parse(text: str) -> tuple[Entry, ...]:
    return tuple(_entry(number, lines) for number, lines in _blocks(text))


def truth_ids(entry: Entry) -> tuple[str, ...]:
    """The ids of the Truth field, split at commas; 'none' means no id."""
    return _ids(entry.fields.get("Truth", ""))


def _ids(value: str) -> tuple[str, ...]:
    parts = (part.strip(" .`\n") for part in value.split(","))
    return tuple(part for part in parts if part and part.lower() != "none")


def dropped_ids(entry: Entry) -> tuple[str, ...]:
    """The ids of the optional Drops truth field."""
    return _ids(entry.fields.get(DROPS, ""))


def standing_truths(
    entries: Iterable[Entry], analysis: str, locked: Iterable[int] | None = None
) -> tuple[tuple[str, ...], tuple[dict, ...]]:
    """The truth ids an analysis's entries name, in order, less those a later
    entry drops; and each drop that stands, with its entry. With `locked`, only
    the entries of those numbers count: one no lock holds adds and drops none."""
    names: dict[str, None] = {}
    dropped: dict[str, dict] = {}
    for entry in entries:
        if entry.fields.get("Analysis") != analysis or is_explanation(entry):
            continue
        if locked is not None and entry.number not in locked:
            continue
        for name in dropped_ids(entry):
            if names.pop(name, 0) is None:
                after = entry.fields.get("After a result", "")
                dropped[name] = {
                    "truth": name,
                    "entry": entry.number,
                    "after_a_result": after,
                }
        for name in truth_ids(entry):
            names[name] = None
            dropped.pop(name, None)
    return tuple(names), tuple(dropped.values())


def is_explanation(entry: Entry) -> bool:
    return EXPLAINS in entry.fields


def explained(entry: Entry) -> tuple[str, ...]:
    """The `<results>/<run>` names of the Explains field, split at commas."""
    parts = entry.fields.get(EXPLAINS, "").split(",")
    plain = (part.strip(" `\n").rstrip(".").strip(" `\n") for part in parts)
    return tuple(name for name in plain if name)


def _is_run(name: str) -> bool:
    folder, _, run = name.partition("/")
    found = _RUN.fullmatch(run)
    return bool(folder and folder not in (".", "..") and found) and not ids.problem(
        found[1]
    )


def _explains_problems(entry: Entry) -> Iterator[str]:
    if not is_explanation(entry):
        return
    names = explained(entry)
    if not names:
        yield "'Explains' names no run"
    for name in names:
        if not _is_run(name):
            yield (
                f"'Explains': '{name}' is not <results>/<run>, a results directory "
                "and a run's name such as 003-other-r1"
            )
    for field in ("Truth", "Pass mark"):
        value = entry.fields.get(field, "")
        if value and value.strip(" .`\n").lower() != "none":
            yield f"an 'Explains' entry takes '{field}: none'"
    if DROPS in entry.fields:
        yield f"an 'Explains' entry takes no '{DROPS}'"


def _drop_problems(entry: Entry, earlier: Iterable[Entry]) -> Iterator[str]:
    """A drop takes away what an earlier entry of the analysis named."""
    if DROPS not in entry.fields or is_explanation(entry):
        return
    drops = dropped_ids(entry)
    if not drops:
        yield f"'{DROPS}' names no truth"
    analysis = entry.fields.get("Analysis", "")
    standing, _ = standing_truths(earlier, analysis)
    for name in drops:
        if name in truth_ids(entry):
            yield f"'{name}' is in both 'Truth' and '{DROPS}'"
        elif name not in standing:
            yield f"'{DROPS}': no earlier entry of {analysis} names '{name}'"


def _field_problems(
    entry: Entry, analyses: set[str] | None, truths: set[str] | None
) -> Iterator[str]:
    for name in FIELDS:
        if not entry.fields.get(name):
            yield f"field '{name}' is missing or empty"
    for name in entry.repeated:
        yield f"field '{name}' appears twice"
    yield from _explains_problems(entry)
    after = entry.fields.get("After a result")
    if after and after not in ("yes", "no"):
        yield "'After a result' must be yes or no"
    analysis = entry.fields.get("Analysis")
    if analyses is not None and analysis and analysis not in analyses:
        yield f"analysis '{analysis}' is not in bench.toml"
    if truths is not None:
        for name in (*truth_ids(entry), *dropped_ids(entry)):
            if name not in truths:
                yield f"truth id '{name}' is not in truth.toml"


def problems(
    text: str, analyses: set[str] | None, truths: set[str] | None
) -> list[str]:
    """Every problem in the log; None skips the check of those ids."""
    found: list[str] = []
    expected, previous = 1, None
    read: list[Entry] = []
    for line_number, lines in _blocks(text):
        try:
            entry = _entry(line_number, lines)
        except MethodLogError as error:
            found.append(str(error))
            continue
        where = f"entry {entry.number}"
        if entry.number != expected:
            found.append(f"{where}: expected number {expected}")
        expected = entry.number + 1
        try:
            date = datetime.date.fromisoformat(entry.date)
        except ValueError:
            found.append(f"{where}: {entry.date} is not a date")
        else:
            if previous and date < previous[0]:
                found.append(
                    f"{where}: date {entry.date} is earlier than entry {previous[1]}"
                )
            previous = (date, entry.number)
        found += [f"{where}: {p}" for p in _field_problems(entry, analyses, truths)]
        found += [f"{where}: {p}" for p in _drop_problems(entry, read)]
        read.append(entry)
    return found or ([] if _blocks(text) else ["no entries"])


def read_log(root: Path) -> str:
    try:
        return (root / LOG_PATH).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise MethodLogError(f"{root / LOG_PATH}: not found") from None


def _bench_analyses(root: Path) -> set[str] | None:
    path = root / declare.BENCH_PATH
    if not path.exists():
        return None
    table = declare.read_toml(path).get("analysis", {})
    return set(table) if isinstance(table, dict) else set()


def _truth_file_ids(root: Path) -> set[str] | None:
    path = root / declare.TRUTH_PATH
    if not path.exists():
        return None
    items = declare.read_toml(path).get("truth", [])
    if not isinstance(items, list):
        return set()
    return {str(item.get("id")) for item in items if isinstance(item, dict)}


def check(root: Path) -> list[str]:
    return problems(read_log(root), _bench_analyses(root), _truth_file_ids(root))


def _selected(text: str, analysis: str) -> Iterator[Entry]:
    """The entries a lock holds: an explanation is not one."""
    return (
        e
        for e in parse(text)
        if e.fields.get("Analysis") == analysis and not is_explanation(e)
    )


def entries_text(text: str, analysis: str) -> str:
    """The exact text of one analysis's entries, for the lock to hash."""
    return "\n".join(entry.text for entry in _selected(text, analysis))


def entry_numbers(text: str, analysis: str) -> tuple[int, ...]:
    return tuple(entry.number for entry in _selected(text, analysis))
