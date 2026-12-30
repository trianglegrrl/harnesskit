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


def no_primary(variant: str | None) -> str:
    """Why a comparison has no `a`; a named variant is named."""
    if not variant:
        return NO_PRIMARY
    return f"no single primary of the subject's variant {variant} to compare with"


def subject_for(
    own: Iterable[Config], subject: str, dataset_of: Callable, other: Config
) -> list[tuple[str, Config | None]]:
    """For each variant of the subject, its primary on the dataset of `other`:
    same input, else same tree, else the only one there is. A variant with a
    primary anywhere among `own` is owed one there: None where it has no
    single one. A subject with no primary at all is one unnamed variant with
    none."""
    dataset = dataset_of(other)
    variants: dict[str, list[Config]] = {}
    for config in own:
        if config.tool == subject and config.primary:
            here = variants.setdefault(config.variant, [])
            if dataset_of(config) == dataset:
                here.append(config)
    chosen: list[tuple[str, Config | None]] = []
    for variant, found in variants.items():
        for key in ("input", "tree"):
            if narrowed := [c for c in found if getattr(c, key) == getattr(other, key)]:
                found = narrowed
        chosen.append((variant, found[0] if len(found) == 1 else None))
    return chosen or [("", None)]


def sides(
    rule: Criterion,
    subject: str,
    own: Iterable[Config],
    others: Iterable[Config],
    dataset_of: Callable,
) -> Iterator[tuple[str | None, str | None, str]]:
    """(variant, a, b) for each comparison: each variant of the subject against
    each other primary; a is None where that variant has no single primary to
    set against b. A criterion that names its two configs has no variant
    (None). `own` holds the configs the subject's side is taken from, `others`
    those it is compared with."""
    if rule.compare == "config-vs-config":
        yield None, rule.a, rule.b
        return
    own = tuple(own)
    for other in others:
        if other.primary and other.tool != subject:
            for variant, found in subject_for(own, subject, dataset_of, other):
                yield variant, found.id if found else None, other.id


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


class Unevaluable(str):
    """A comparison of a criterion that could never be made. `whole` is set
    where this leaves no comparison of the criterion that could be met, its
    guards counted: no verdict against any other tool could then be "met"."""

    whole: bool = False


NO_RIVAL = "no other tool has a primary config to compare with"
NOTHING_SCORED = "the analysis has no scoring_trees, so nothing is scored"
_EVERY = -1  # stands for every pair of the criterion


def _of_criterion(
    rule: Criterion,
    pairs: list[tuple[str | None, str | None, str]],
    scored_on: dict[str, set[tuple[str, str]]],
    scores: bool,
    which: str,
) -> Iterator[tuple[str, str, int]]:
    """(measure, what is wrong, which pair) for each comparison that could
    never be made."""
    if not pairs:
        yield rule.measure, NO_RIVAL, _EVERY
        return
    for index, (variant, a, b) in enumerate(pairs):
        if a is None:
            yield rule.measure, f"{no_primary(variant)} {b}", index
    for measure in dict.fromkeys((rule.measure, *rule.guard)):
        if measure in FIGURES:
            continue
        if not scores:
            yield measure, NOTHING_SCORED, _EVERY
            continue
        for index, (_, a, b) in enumerate(pairs):
            if a is None or a not in scored_on or b not in scored_on:
                continue
            both = scored_on[a] & scored_on[b]
            if not any(yields(measure, kind) for _, kind in both):
                why = f"no truth {which}yields this for both {a} and {b}"
                yield measure, why, index


def unevaluable(
    bench: Bench,
    analysis: Analysis,
    truths: Iterable[tuple[Truth, str]],
    which: str = "",
) -> list[Unevaluable]:
    """A line for each comparison of a criterion that could never be made,
    whatever the results. `which` says which truths were looked at. A config
    whose input is not declared yet is left out."""
    runs = {t.id for t in bench.tools if t.status == "run"}
    of_input = {i.id: i.dataset for i in bench.inputs}
    configs = tuple(
        c
        for c in bench.configs
        if analysis.id in c.analysis and c.tool in runs and c.input in of_input
    )

    def dataset_of(config: Config) -> str:
        return of_input[config.input]

    scored_on = _truths_of(configs, dataset_of, truths)
    subject = bench.subject.id if bench.subject else ""
    scores = bool(analysis.scoring_trees)
    found = []
    for number, rule in enumerate(analysis.criterion, start=1):
        pairs = list(sides(rule, subject, configs, configs, dataset_of))
        wrong = list(_of_criterion(rule, pairs, scored_on, scores, which))
        stopped = {index for _, _, index in wrong}
        whole = _EVERY in stopped or (bool(pairs) and len(stopped) == len(pairs))
        for measure, why, _ in wrong:
            line = Unevaluable(f"criterion {number} ({measure}): {why}")
            line.whole = whole
            found.append(line)
    return found
