"""`hk bench score` (SPEC section 5): canaries first, then every relation."""

from __future__ import annotations

import dataclasses
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

from harnesskit import (
    held,
    canary,
    cells,
    cleantree,
    codecheck,
    gitrepo,
    declare,
    parsed,
    results,
    standing,
    truthsets,
)
from harnesskit.declare_model import Analysis, Config

RELATIONS = ("exact", "deeper", "shallower", "same", "above", "below")
RELATIONS += ("conflict", "no call", "unplaceable", "failed")
_ERRORS = (cells.CellError, canary.CanaryError, truthsets.TruthError)
_ERRORS += (gitrepo.GitError, held.UnheldImport)
_ERRORS += (results.ResultsError, standing.StandingError, parsed.ParsedError)


class ScoreError(Exception):
    """The results are not scored."""


@dataclass(frozen=True)
class Cell:
    config: str
    tool: str
    truth: str
    kind: str
    tree: str
    repetition: int
    units: Mapping[str, cells.Unit]
    truth_unplaceable: int = 0
    against: str = ""  # self-consistency: the full-depth configuration


@dataclass(frozen=True)
class Context:
    """What was checked before scoring, for the export to build on."""

    loaded: declare.Declarations
    analysis: Analysis
    configs: tuple[Config, ...]
    found: results.Results
    standing: standing.Standing
    truths: tuple[truthsets.TruthSet, ...]
    # configs whose tool could not read the input: listed, never scored
    unreadable: tuple[Config, ...] = ()

    def runs(self, config: str) -> list[results.RunResult]:
        own = [r for r in self.found.runs if r.config == config]
        return sorted(own, key=lambda r: r.record["repetition"])

    def dataset(self, config: Config) -> str:
        return next(i.dataset for i in self.loaded.bench.inputs if i.id == config.input)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _row(cell: Cell) -> dict:
    units = cell.units.values()
    seen = Counter(u.relation for u in units)
    return {
        "config": cell.config,
        "tool": cell.tool,
        "truth": cell.truth,
        "tree": cell.tree,
        "repetition": cell.repetition,
        "against": cell.against,
        "n": len(cell.units),
        "counts": {name: seen[name] for name in RELATIONS},
        "detail": _mean([u.depth for u in units if u.depth is not None]),
        "detail_alternative": _mean(
            [u.alternative for u in units if u.alternative is not None]
        ),
        "truth_unplaceable": cell.truth_unplaceable,
    }


@dataclass(frozen=True)
class Score:
    context: Context
    cells: tuple[Cell, ...]
    disagreement: Mapping[str, int]
    shuffles: tuple[dict, ...] = ()  # what each shuffle canary showed

    @property
    def canaried(self) -> frozenset[tuple[str, str]]:
        """The (truth, tree) pairs whose shuffle canary was tried."""
        return frozenset((s["truth"], s["tree"]) for s in self.shuffles)

    def changes(self) -> Iterator[dict]:
        """How many calls change relation between two scoring trees."""
        for one, two in combinations(self.cells, 2):
            same = ("config", "truth", "repetition", "against")
            if any(getattr(one, k) != getattr(two, k) for k in same):
                continue
            moved = sum(
                one.units[k].relation != two.units[k].relation
                for k in one.units.keys() & two.units.keys()
            )
            yield {
                "config": one.config,
                "truth": one.truth,
                "repetition": one.repetition,
                "trees": [one.tree, two.tree],
                "changed": moved,
            }

    def report(self) -> dict:
        context = self.context
        return {
            "analysis": context.analysis.id,
            "lock": context.standing.name,
            "rows": [_row(cell) for cell in self.cells],
            "relation_changes": list(self.changes()),
            "disagreement": dict(self.disagreement),
            "cannot_read": [c.id for c in context.unreadable],
            "shuffle_check": [dict(s) for s in self.shuffles],
            "truths": [
                {
                    "id": t.truth.id,
                    "kind": t.truth.kind,
                    "reported_as": truthsets.REPORTED_AS[t.truth.kind],
                    "cannot_show": t.truth.cannot_show,
                    "labels_made_by": t.truth.labels_made_by,
                    "shares": {
                        name: list(getattr(t.truth, name))
                        for name in ("reference_data", "conventions", "code", "people")
                    },
                    "shares_reason": t.truth.shares_reason,
                }
                for t in context.truths
            ],
        }


def _complete(context: Context) -> None:
    """Every configuration run as often as declared, and nothing else."""
    declared = {c.id: c for c in context.configs}
    for run in context.found.runs:
        if run.config not in declared:
            raise ScoreError(f"{run.name}: undeclared run of '{run.config}'")
    for config in context.configs:
        done = [r.record["repetition"] for r in context.runs(config.id)]
        if done != list(range(1, config.repetitions + 1)):
            raise ScoreError(f"config {config.id}: repetitions are missing")


def _context(root: Path, analysis: str, folder: Path) -> Context:
    """Everything checked that must hold before project code is imported."""
    loaded = declare.load(root)
    found = results.load(folder)
    if found.meta.get("analysis") != analysis:
        raise ScoreError(f"{folder}: these are results of another analysis")
    held = standing.check(root, analysis, found)
    if loaded.problems or loaded.placeholders:
        raise ScoreError("hk bench check does not pass")
    files, ignored = held.record["protocol"]["files"], loaded.bench.ignore_dirs
    if strays := cleantree.importable(root, files, (folder,), ignored):
        raise ScoreError(f"not tracked by git: {', '.join(strays[:5])}")
    declared = next(a for a in loaded.bench.analyses if a.id == analysis)
    runs = {t.id for t in loaded.bench.tools if t.status == "run"}
    configs = tuple(
        c for c in loaded.bench.configs if analysis in c.analysis and c.tool in runs
    )
    truths = ()
    if declared.scoring_trees:
        truths = truthsets.named_by_log(
            root, analysis, loaded.bench, loaded.truths, held.record["log_entries"]
        )
        if not truths:
            raise ScoreError(f"no truth is named in the method log for {analysis}")
    context = Context(loaded, declared, configs, found, held, truths)
    _complete(context)
    return _set_apart(context)


def _set_apart(context: Context) -> Context:
    apart = []
    for config in context.configs:
        statuses = {
            r.record["status"] == "cannot-read" for r in context.runs(config.id)
        }
        if statuses == {True, False}:
            raise ScoreError(
                f"config {config.id}: the input was read in some repetitions only"
            )
        if True in statuses:
            apart.append(config)
    rest = tuple(c for c in context.configs if c not in apart)
    return dataclasses.replace(context, configs=rest, unreadable=tuple(apart))


def _disagreement(context: Context) -> dict[str, int]:
    found = {}
    tools = {t.id: t for t in context.loaded.bench.tools}
    for config in context.configs:
        rows = [r.rows for r in context.runs(config.id)]
        found[config.id] = parsed.differing(rows)
        if found[config.id] and not tools[config.tool].stochastic:
            raise ScoreError(
                f"config {config.id}: calls differ between repetitions of a tool "
                "not declared stochastic"
            )
    return found


def _sides(context: Context, truth: truthsets.TruthSet) -> Iterator[tuple]:
    """(config, repetition, first rows, second rows, the other config). A
    self-consistency pair names its two configs, which are on two datasets when
    one input is a reduced copy: the truth's dataset selects neither."""
    if truth.truth.kind != "self-consistency":
        on_it = [c for c in context.configs if context.dataset(c) == truth.dataset]
        for config in on_it:
            for run in context.runs(config.id):
                yield config, run.record["repetition"], run.rows, run.rows, ""
        return
    ids = {c.id: c for c in context.configs}
    apart = {c.id for c in context.unreadable}
    for reduced, full in truth.truth.config_pairs:
        if reduced in apart or full in apart:
            continue
        if reduced not in ids and full not in ids:
            continue
        whole = context.runs(full)
        for number, run in enumerate(context.runs(reduced)):
            other = whole[number % len(whole)]
            yield ids[reduced], run.record["repetition"], run.rows, other.rows, full


def _cells(context: Context, truth, placed: cells.Placed) -> Iterator[Cell]:
    for config, repetition, first, second, against in _sides(context, truth):
        unplaced = 0
        if truth.labels:
            units, unplaced = cells.against_truth(placed, first, truth.labels)
        else:
            units = cells.between(placed, first, second, truth.pairs)
        yield Cell(
            config.id,
            config.tool,
            truth.truth.id,
            truth.truth.kind,
            placed.tree,
            repetition,
            units,
            unplaced,
            against,
        )


def _shuffle_canary(context: Context, truth, placed, floor: float) -> dict | None:
    """What the shuffle showed, or None when there was nothing to try it on. A
    self-consistency truth is about a reduced configuration, which is often not
    a primary one."""
    units = []
    every = truth.truth.kind == "self-consistency"
    for config, repetition, first, second, _ in _sides(context, truth):
        if repetition != 1 or not (every or config.primary):
            continue
        if truth.labels:
            labels = cells.shuffled_labels(truth.labels)
            units.append(cells.against_truth(placed, first, labels)[0])
        else:
            calls = {sample: row.call for sample, row in second.items()}
            pairs = cells.shuffled_pairs(truth.pairs, calls.get)
            units.append(cells.between(placed, first, second, pairs))
    what = "labels" if truth.labels else "pair partners"
    if not units:
        return None
    where = f"{what} of {truth.truth.id} on {placed.tree}"
    about = {"truth": truth.truth.id, "tree": placed.tree, "shuffled": what}
    return about | canary.shuffled(where, units, floor)


def _truncation_canaries(root: Path, context: Context) -> None:
    tools = {t.id: t for t in context.loaded.bench.tools}
    done: set[str] = set()
    for run in context.found.runs:
        tool = tools[run.record["tool"]]
        if tool.id in done or run.record["status"] != "ok":
            continue
        done.add(tool.id)
        canary.truncated_output(root, tool.parser, run, tuple(run.rows))


def _cells_of_all(root: Path, context: Context) -> tuple[tuple[Cell, ...], tuple]:
    """Every cell, and what the shuffle showed for each truth and tree it was
    tried on."""
    trees = {t.id: t for t in context.loaded.bench.trees}
    floor = context.analysis.canary_conflict_floor
    if context.truths and floor is None:
        raise ScoreError("the analysis declares no canary_conflict_floor")
    found, shuffles = [], []
    with declare.importing_from(root):
        _truncation_canaries(root, context)
        for name in context.analysis.scoring_trees:
            placed = cells.place(root, trees[name])
            for truth in context.truths:
                if shown := _shuffle_canary(context, truth, placed, floor):
                    shuffles.append(shown)
                found += _cells(context, truth, placed)
    return tuple(found), tuple(shuffles)


def checked(root: Path, analysis: str, folder: Path) -> Context:
    """The first stage: results, lock and declarations belong together."""
    try:
        return _context(root.resolve(), analysis, folder.resolve())
    except _ERRORS as error:
        raise ScoreError(str(error)) from None


def holding(root: Path, context: Context):
    """What is imported must be in one of the lock's hashes."""
    record = context.standing.record
    files = frozenset(record["protocol"]["files"])
    return held.holding(root, files | frozenset(record["subject"]["repository_code"]))


def _import_code(root: Path, context: Context) -> None:
    """Every parser and mapping of the analysis, before anything is scored."""
    bench, analysis = context.loaded.bench, context.analysis
    if problems := codecheck.failures(root, bench, analysis):
        raise ScoreError("; ".join(problems))


def scored(root: Path, context: Context) -> Score:
    """The second stage: the canaries, then every relation."""
    try:
        disagreement = _disagreement(context)
        with holding(root, context):
            _import_code(root.resolve(), context)
            found, shuffles = _cells_of_all(root.resolve(), context)
        return Score(context, found, disagreement, shuffles)
    except _ERRORS as error:
        raise ScoreError(str(error)) from None


def score(root: Path, analysis: str, folder: Path) -> Score:
    """Score a scored run's results against the truths of its method log."""
    return scored(root, checked(root, analysis, folder))


def lines(report: dict) -> Iterator[str]:
    for config in report["cannot_read"]:
        yield f"{config}: the tool cannot read its input; not scored"
    for shown in report["shuffle_check"]:
        yield (
            f"shuffled {shown['shuffled']} of {shown['truth']} on {shown['tree']}: "
            f"conflict share {shown['conflict_share']:.2f} "
            f"({shown['conflicts']} of {shown['compared']} compared; "
            f"floor {shown['floor']})"
        )
    for row in report["rows"]:
        counts = " ".join(f"{k}={v}" for k, v in row["counts"].items() if v)
        detail = "-" if row["detail"] is None else f"{row['detail']:.2f}"
        yield (
            f"{row['config']} {row['truth']} {row['tree']} r{row['repetition']}: "
            f"n={row['n']} {counts} detail={detail}"
        )
    for change in report["relation_changes"]:
        yield (
            f"{change['config']} {change['truth']} r{change['repetition']}: "
            f"{change['changed']} call(s) change between {' and '.join(change['trees'])}"
        )
    for config, count in report["disagreement"].items():
        if count:
            yield f"{config}: {count} sample(s) differ between repetitions"
