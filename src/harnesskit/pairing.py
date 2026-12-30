"""Which configurations a criterion compares, and whether a truth could ever
yield its measure for both: from the declarations, before anything is run."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator

from harnesskit.declare_model import Analysis, Bench, Config, Criterion, Truth

PAIR_KINDS = ("pair-consistency", "self-consistency")
FIGURES = ("wall_s", "cpu_s", "peak_mb")
NO_PRIMARY = "no single primary of the subject to compare with"


def yields(measure: str, kind: str) -> bool:
    """Whether a truth of this kind gives the measure."""
    if measure == "pair-conflicts":
        return kind in PAIR_KINDS
    if measure in ("conflicts", "exact"):
        return kind not in PAIR_KINDS
    return True


def subject_for(
    own: Iterable[Config], subject: str, dataset_of: Callable, other: Config
) -> Config | None:
    """The subject's primary on the same dataset: same input, else same tree,
    else the only one there is."""
    dataset = dataset_of(other)
    found = [
        c for c in own if c.tool == subject and c.primary and dataset_of(c) == dataset
    ]
    for key in ("input", "tree"):
        if narrowed := [c for c in found if getattr(c, key) == getattr(other, key)]:
            found = narrowed
    return found[0] if len(found) == 1 else None


def sides(
    rule: Criterion,
    subject: str,
    own: Iterable[Config],
    others: Iterable[Config],
    dataset_of: Callable,
) -> Iterator[tuple[str | None, str]]:
    """(a, b) for each comparison; a is None where the subject has no single
    primary to set against b. `own` holds the configs the subject's side is
    taken from, `others` those it is compared with."""
    if rule.compare == "config-vs-config":
        yield rule.a, rule.b
        return
    own = tuple(own)
    for other in others:
        if other.primary and other.tool != subject:
            found = subject_for(own, subject, dataset_of, other)
            yield found.id if found else None, other.id


def _truths_of(
    configs: tuple[Config, ...],
    dataset_of: Callable,
    truths: Iterable[tuple[Truth, str]],
) -> dict[str, set[tuple[str, str]]]:
    """For each config, the (truth, kind) it would be scored on. A
    self-consistency truth is scored for the reduced config of each pair."""
    ids = {c.id for c in configs}
    found: dict[str, set[tuple[str, str]]] = {c.id: set() for c in configs}
    for truth, dataset in truths:
        about = (truth.id, truth.kind)
        if truth.kind != "self-consistency":
            for config in configs:
                if dataset and dataset_of(config) == dataset:
                    found[config.id].add(about)
            continue
        for reduced, full in truth.config_pairs:
            if reduced in ids and full in ids:
                found[reduced].add(about)
    return found


def declared_datasets(bench: Bench, truths: Iterable[Truth]) -> list[tuple[Truth, str]]:
    """Each truth with the dataset scoring would take for it."""
    found = []
    for truth in truths:
        dataset = truth.dataset
        if truth.kind in PAIR_KINDS and not dataset:
            named = (d.id for d in bench.datasets if d.pairs == truth.pairs)
            dataset = next(named, "")
        found.append((truth, dataset))
    return found


def unevaluable(
    bench: Bench,
    analysis: Analysis,
    truths: Iterable[tuple[Truth, str]],
    which: str = "",
) -> list[str]:
    """A line for each comparison of a criterion that could never be made,
    whatever the results. `which` says which truths were looked at."""
    runs = {t.id for t in bench.tools if t.status == "run"}
    configs = tuple(
        c for c in bench.configs if analysis.id in c.analysis and c.tool in runs
    )
    of_input = {i.id: i.dataset for i in bench.inputs}

    def dataset_of(config: Config) -> str:
        return of_input[config.input]

    scored_on = _truths_of(configs, dataset_of, truths)
    subject = bench.subject.id if bench.subject else ""
    found = []
    for number, rule in enumerate(analysis.criterion, start=1):
        pairs = list(sides(rule, subject, configs, configs, dataset_of))
        for a, b in pairs:
            if a is None:
                found.append(f"criterion {number} ({rule.measure}): {NO_PRIMARY} {b}")
        for measure in dict.fromkeys((rule.measure, *rule.guard)):
            if measure in FIGURES:
                continue
            for a, b in pairs:
                if a is None or a not in scored_on or b not in scored_on:
                    continue
                both = scored_on[a] & scored_on[b]
                if not any(yields(measure, kind) for _, kind in both):
                    found.append(
                        f"criterion {number} ({measure}): no truth {which}yields "
                        f"this for both {a} and {b}"
                    )
    return found
