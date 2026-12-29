"""The pass marks an analysis declares, judged from the cells and figures."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from harnesskit import stats
from harnesskit.cells import NOT_COMPARED
from harnesskit.declare_model import Config, Criterion
from harnesskit.declare_parse32 import PAIRED
from harnesskit.score import Cell, Score

MET, NOT_MET, UNKNOWN = "met", "not met", "cannot be evaluated"
TOO_FEW = "too few samples for this test"
_HIGHER = ("exact", "detail")
_RELATION = {
    "pair-conflicts": "conflict",
    "conflicts": "conflict",
    "exact": "exact",
    "no-call": "no call",
    "unplaceable": "unplaceable",
    "failed": "failed",
}
_PAIR_KINDS = ("pair-consistency", "self-consistency")
_FIGURES = ("wall_s", "cpu_s", "peak_mb")


def _yields(measure: str, cell: Cell) -> bool:
    if measure == "pair-conflicts":
        return cell.kind in _PAIR_KINDS
    if measure in ("conflicts", "exact"):
        return cell.kind not in _PAIR_KINDS
    return True


def _matched(score: Score, measure: str, a: str, b: str) -> Iterator[tuple]:
    """Cells of the two configurations on the same truth, tree and repetition;
    fewer repetitions of b are used again in turn."""
    own = [c for c in score.cells if c.config == a and _yields(measure, c)]
    theirs: dict[tuple[str, str], list[Cell]] = {}
    for cell in score.cells:
        if cell.config == b:
            theirs.setdefault((cell.truth, cell.tree), []).append(cell)
    for cell in own:
        others = theirs.get((cell.truth, cell.tree))
        if others:
            yield cell, others[(cell.repetition - 1) % len(others)]


def _no_worse(rule: Criterion, measure: str, a: float, b: float) -> bool:
    """Whether a passes against b, leaving any test aside."""
    higher = measure in _HIGHER
    if rule.rule == "within-margin":
        return a >= b * (1 - rule.margin) if higher else a <= b * (1 + rule.margin)
    return a >= b if higher else a <= b


def _counted(rule: Criterion, measure: str, one: Cell, two: Cell) -> dict:
    if one.units.keys() != two.units.keys():
        return {"met": None, "reason": "the two cover different samples or pairs"}
    wanted = _RELATION[measure]
    pairs = [
        (one.units[k].relation == wanted, two.units[k].relation == wanted)
        for k in one.units
    ]
    a, b = sum(x for x, _ in pairs), sum(y for _, y in pairs)
    a_only = sum(x and not y for x, y in pairs)
    b_only = sum(y and not x for x, y in pairs)
    met = _no_worse(rule, measure, a, b)
    found = {"a_value": a, "b_value": b, "a_only": a_only, "b_only": b_only}
    if rule.test:
        found["p"] = stats.mcnemar_exact(a_only, b_only)
        if rule.rule == "not-worse" and not met:
            # 2 / 2**N: the p of every one of the N units disagreeing
            if 2 / 2 ** len(pairs) >= rule.alpha:
                return found | {"n": len(pairs), "met": None, "reason": TOO_FEW}
            met = found["p"] >= rule.alpha
            found["observed_worse"] = True
    return found | {"n": len(pairs), "met": met}


def _placed(cell: Cell) -> set[str]:
    """Units with every call placed: a pair with one has that one's depth."""
    return {k for k, u in cell.units.items() if u.relation not in NOT_COMPARED}


def _detail(rule: Criterion, one: Cell, two: Cell) -> dict:
    """Both means over the units both sides placed, so that declining the hard
    ones does not count as detail; how many only one placed is reported."""
    if one.units.keys() != two.units.keys():
        return {"met": None, "reason": "the two cover different samples or pairs"}
    a, b = _placed(one), _placed(two)
    both = sorted(a & b)
    found = {"n": len(both), "a_only_placed": len(a - b), "b_only_placed": len(b - a)}
    if not both:
        return found | {"met": None, "reason": "no unit was placed by both"}
    means = [sum(c.units[k].depth for k in both) / len(both) for c in (one, two)]
    met = _no_worse(rule, "detail", *means)
    return found | {"a_value": means[0], "b_value": means[1], "met": met}


def _figure(rule: Criterion, measure: str, a: dict, b: dict) -> dict:
    values = a.get(measure), b.get(measure)
    if None in values:
        why = "not publishable" if measure == "peak_mb" else "not measured"
        return {"met": None, "reason": f"{measure} is {why}"}
    met = _no_worse(rule, measure, *values)
    return {"a_value": values[0], "b_value": values[1], "met": met}


def _compare(
    score: Score, figures: Mapping, rule: Criterion, measure: str, a: str, b: str
) -> Iterator[dict]:
    about = {"measure": measure, "a": a, "b": b}
    if measure in _FIGURES:
        yield about | _figure(rule, measure, figures[a], figures[b])
        return
    matched = list(_matched(score, measure, a, b))
    if not matched:
        yield about | {"met": None, "reason": "no truth yields this for both"}
    for one, two in matched:
        where = {"truth": one.truth, "tree": one.tree, "repetition": one.repetition}
        if measure in PAIRED:
            yield about | where | _counted(rule, measure, one, two)
        else:
            yield about | where | _detail(rule, one, two)


def _subject_for(score: Score, other: Config) -> Config | None:
    """The subject's primary on the same dataset: same input, else same tree,
    else the only one there is."""
    subject = score.context.loaded.bench.subject.id
    dataset = score.context.dataset(other)
    found = [
        c
        for c in score.context.configs
        if c.tool == subject and c.primary and score.context.dataset(c) == dataset
    ]
    for key in ("input", "tree"):
        if narrowed := [c for c in found if getattr(c, key) == getattr(other, key)]:
            found = narrowed
    return found[0] if len(found) == 1 else None


def _sides(score: Score, rule: Criterion) -> Iterator[tuple[str | None, str]]:
    if rule.compare == "config-vs-config":
        yield rule.a, rule.b
        return
    subject = score.context.loaded.bench.subject.id
    for other in (*score.context.configs, *score.context.unreadable):
        if other.primary and other.tool != subject:
            own = _subject_for(score, other)
            yield own.id if own else None, other.id


def _verdict(rule: Criterion, comparisons: list[dict]) -> str:
    found = [c["met"] for c in comparisons]
    if False in found:
        return NOT_MET
    if any(c.get("reason") == TOO_FEW for c in comparisons):
        return f"{UNKNOWN}: {TOO_FEW}"
    if None in found or not found:
        return UNKNOWN
    tested = [c for c in comparisons if "p" in c]
    if rule.rule != "not-worse" or not tested:
        return MET + _worse_guards(rule, comparisons)
    # no difference was detected, which does not show the two equivalent
    weakest = min(tested, key=lambda c: c["p"])
    said = f"not shown worse ({_numbers(weakest)})"
    return said + _worse_guards(rule, comparisons)


def _numbers(comparison: dict) -> str:
    return f"p = {comparison['p']:.3g}, n = {comparison['n']}"


def _worse_guards(rule: Criterion, comparisons: list[dict]) -> str:
    """A guard observed worse passes on its test alone: the verdict names it."""
    named = dict.fromkeys(
        f"; {c['measure']} not shown worse ({_numbers(c)})"
        for c in comparisons
        if c.get("observed_worse") and c["measure"] != rule.measure
    )
    return "".join(named)


def _judge(score: Score, figures: Mapping, rule: Criterion) -> list[dict]:
    comparisons = []
    apart = {c.id for c in score.context.unreadable}
    for a, b in _sides(score, rule):
        if a in apart or b in apart:
            reason = "the tool cannot read this input"
            comparisons.append({"a": a, "b": b, "met": None, "reason": reason})
            continue
        if a is None:
            reason = "no single primary of the subject to compare with"
            comparisons.append({"b": b, "met": None, "reason": reason})
            continue
        comparisons += _compare(score, figures, rule, rule.measure, a, b)
        for name in rule.guard:  # a guard must also be not worse
            guard = Criterion(**vars(rule) | {"measure": name, "rule": "not-worse"})
            comparisons += _compare(score, figures, guard, name, a, b)
    return comparisons


def _beside(rule: Criterion, comparison: dict) -> dict:
    """A margin is a share of one side's value: say which."""
    if rule.rule != "within-margin" or comparison.get("measure") != rule.measure:
        return comparison
    return comparison | {"margin": rule.margin, "margin_relative_to": comparison["b"]}


def evaluate(score: Score, figures: Mapping[str, dict]) -> list[dict]:
    """One entry per declared criterion, with the verdict and its numbers."""
    found = []
    for number, rule in enumerate(score.context.analysis.criterion, start=1):
        comparisons = [_beside(rule, c) for c in _judge(score, figures, rule)]
        found.append(
            {
                "criterion": number,
                "measure": rule.measure,
                "compare": rule.compare,
                "rule": rule.rule,
                "verdict": _verdict(rule, comparisons),
                "comparisons": comparisons,
            }
        )
    return found
