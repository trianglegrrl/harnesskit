"""The truth sources an analysis relies on, read from their files."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from harnesskit import ids, methodlog
from harnesskit.declare_model import Bench, Truth

REPORTED_AS = {
    "independent-data": "accuracy",
    "pair-consistency": "error detection",
    "self-consistency": "consistency with its own call",
    "simulated": "accuracy on simulated data",
    "tool-made": "concordance",
}


class TruthError(Exception):
    """A truth source the analysis names cannot be used."""


@dataclass(frozen=True)
class TruthSet:
    truth: Truth
    dataset: str
    labels: Mapping[str, str]  # sample -> node name, for kinds with labels
    pairs: tuple[tuple[str, str], ...]


def _two_columns(path: Path) -> list[tuple[str, str]]:
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 2 or not all(f.strip() for f in fields):
            raise TruthError(f"{path.name}: line {number}: needs two columns")
        rows.append((fields[0].strip(), fields[1].strip()))
    if not rows:
        raise TruthError(f"{path.name}: no rows")
    return rows


def _truth_set(root: Path, bench: Bench, truth: Truth) -> TruthSet:
    paired = truth.kind in ("pair-consistency", "self-consistency")
    dataset = truth.dataset
    if paired and not dataset:
        dataset = next((d.id for d in bench.datasets if d.pairs == truth.pairs), "")
    if not dataset or not (truth.pairs if paired else truth.labels):
        needed = "'pairs' and 'dataset'" if paired else "'labels' and 'dataset'"
        raise TruthError(f"truth {truth.id}: scoring needs {needed}")
    if paired:
        return TruthSet(truth, dataset, {}, tuple(_two_columns(root / truth.pairs)))
    labels = _two_columns(root / truth.labels)
    if len(dict(labels)) != len(labels):
        raise TruthError(f"{truth.labels}: a sample appears twice")
    return TruthSet(truth, dataset, dict(labels), ())


def _samples(root: Path, bench: Bench, dataset: str) -> set[str]:
    """The ids a run on the dataset is given, read as the runner reads them."""
    path = next(d.samples for d in bench.datasets if d.id == dataset)
    return set(ids.sample_ids(root / path))


def _sides_datasets(bench: Bench, analysis: str, found: TruthSet) -> set[tuple]:
    """(first side's dataset, second side's) for each thing compared."""
    of_input = {i.id: i.dataset for i in bench.inputs}
    on = {c.id: of_input[c.input] for c in bench.configs if analysis in c.analysis}
    if found.truth.kind != "self-consistency":
        own = found.dataset
        return {(own, own)} if own in on.values() else set()
    pairs = [p for p in found.truth.config_pairs if on.keys() & set(p)]
    for pair in pairs:
        if missing := [name for name in pair if name not in on]:
            raise TruthError(
                f"truth {found.truth.id}: {missing[0]} is not a config of {analysis}"
            )
    return {(on[reduced], on[full]) for reduced, full in pairs}


def _check_fits(root: Path, bench: Bench, analysis: str, found: TruthSet) -> None:
    """A config of the analysis uses the truth, and every sample it names was
    given to the side it is compared on."""
    sides = _sides_datasets(bench, analysis, found)
    if not sides:
        raise TruthError(f"truth {found.truth.id}: no config of {analysis} uses it")
    firsts = set(found.labels) | {one for one, _ in found.pairs}
    seconds = {two for _, two in found.pairs}
    file = found.truth.pairs if found.pairs else found.truth.labels
    for datasets in sorted(sides):
        for column, (named, dataset) in enumerate(zip((firsts, seconds), datasets), 1):
            if extra := sorted(named - _samples(root, bench, dataset)):
                raise TruthError(
                    f"truth {found.truth.id}: sample {extra[0]} is not in dataset "
                    f"{dataset}; it is in {file}, column {column}: give that dataset "
                    "its own file or remove the row"
                )


def named_by_log(
    root: Path,
    analysis: str,
    bench: Bench,
    truths: tuple[Truth, ...],
    locked: list[int],
) -> tuple[TruthSet, ...]:
    """The truths the analysis's locked method-log entries rely on.

    `locked` holds the entry numbers the lock was made with: an entry added
    later, perhaps after the results were seen, adds no truth. Where the
    analysis is scored, each truth is also checked against what it is compared
    with; `lock add` and scoring both come through here.
    """
    entries = methodlog.parse(methodlog.read_log(root))
    named = [
        name
        for entry in entries
        if entry.number in locked
        and entry.fields.get("Analysis") == analysis
        and not methodlog.is_explanation(entry)
        for name in methodlog.truth_ids(entry)
    ]
    known = {t.id: t for t in truths}
    found = tuple(
        _truth_set(root, bench, known[name])
        for name in dict.fromkeys(named)
        if name in known
    )
    if any(a.id == analysis and a.scoring_trees for a in bench.analyses):
        for truth in found:
            _check_fits(root, bench, analysis, truth)
    return found
