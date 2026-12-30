"""The pass marks an analysis declares, judged from the cells and figures."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from harnesskit import pairing, stats
from harnesskit.cells import NOT_COMPARED
from harnesskit.declare_model import Criterion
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
# a conflict takes two placed calls; the other counts are of the unplaced
_NEEDS_BOTH_PLACED = ("conflicts", "pair-conflicts")
NONE_BY_BOTH = "no unit was placed by both"
_FIGURES = pairing.FIGURES


def _yields(measure: str, cell: Cell) -> bool:
    return pairing.yields(measure, cell.kind)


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
    shown = _placement(one, two)
    if measure in _NEEDS_BOTH_PLACED and not shown["both_placed"]:
        # nothing placed is never a conflict: neither side can win or lose
        return shown | {"n": len(one.units), "met": None, "reason": NONE_BY_BOTH}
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
    found |= shown
    if rule.rule == "better":  # judged with the criterion's other tests: _holm
        found["p"] = stats.mcnemar_exact(a_only, b_only)
        found["observed_better"] = a > b if measure in _HIGHER else a < b
        # open until its other repetitions are in; lost if it could never pass
        could = found["observed_better"] and found["p"] <= rule.alpha
        return found | {"n": len(pairs), "met": None if could else False}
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


def _placement(one: Cell, two: Cell) -> dict:
    """How many units each side placed, and how many both did."""
    a, b = _placed(one), _placed(two)
    return {"a_placed": len(a), "b_placed": len(b), "both_placed": len(a & b)}


def _detail(rule: Criterion, one: Cell, two: Cell) -> dict:
    """Both means over the units both sides placed, so that declining the hard
    ones does not count as detail; how many only one placed is reported."""
    if one.units.keys() != two.units.keys():
        return {"met": None, "reason": "the two cover different samples or pairs"}
    a, b = _placed(one), _placed(two)
    both = sorted(a & b)
    found = {"n": len(both), "a_only_placed": len(a - b), "b_only_placed": len(b - a)}
    if not both:
        return found | {"met": None, "reason": NONE_BY_BOTH}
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


def _sides(
    score: Score, rule: Criterion
) -> Iterator[tuple[str | None, str | None, str]]:
    """The pairing `lock add` checked from the declarations, on what was run."""
    if rule.compare == "config-vs-config":  # names its two sides itself
        yield None, rule.a, rule.b
        return
    context = score.context
    # a config that could not read its input is still a side: left out, a
    # variant of the subject would vanish behind the ones that ran
    every = (*context.configs, *context.unreadable)
    yield from pairing.sides(
        rule, context.loaded.bench.subject.id, every, every, context.dataset
    )


def _verdict(rule: Criterion, comparisons: list[dict]) -> str:
    found = [c["met"] for c in comparisons]
    if False in found:
        return NOT_MET
    if any(c.get("reason") == TOO_FEW for c in comparisons):
        return f"{UNKNOWN}: {TOO_FEW}"
    if None in found or not found:
        return UNKNOWN
    tested = [c for c in comparisons if "p" in c]
    if rule.rule == "better":
        own = [c for c in tested if "family" in c]
        weakest = max(own, key=lambda c: c["p"])
        said = f"{MET} (largest {_numbers(weakest)}; Holm over {weakest['family']})"
        return said + _worse_guards(rule, comparisons)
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
    for variant, a, b in _sides(score, rule):
        of = {} if variant is None else {"variant": variant}
        if a in apart or b in apart:
            reason = "the tool cannot read this input"
            comparisons.append(of | {"a": a, "b": b, "met": None, "reason": reason})
            continue
        if a is None:
            reason = pairing.no_primary(variant)
            comparisons.append(of | {"b": b, "met": None, "reason": reason})
            continue
        found = list(_compare(score, figures, rule, rule.measure, a, b))
        for name in rule.guard:  # a guard must also be not worse
            plain = {"measure": name, "rule": "not-worse", "correction": ""}
            guard = Criterion(**vars(rule) | plain)
            found += _compare(score, figures, guard, name, a, b)
        comparisons += [of | c for c in found]
    return comparisons


UNTESTED = "another repetition could not be tested"


def _holm(rule: Criterion, comparisons: list[dict]) -> list[dict]:
    """Judge the tests of a `better` criterion together (Holm 1979, Scand. J.
    Statist. 6:65). The family is every comparison on the criterion's own
    measure: each variant, a, b, truth and tree once, whatever the
    repetitions. One that could not be made at all counts as one test,
    whatever truths and trees it would have covered. The smallest p must be at
    most alpha / m, the next alpha / (m - 1), and so on; after the first that
    is not, none is met."""
    own = [c for c in comparisons if c.get("measure", rule.measure) == rule.measure]
    members: dict[tuple, list[dict]] = {}
    for c in own:
        key = (c.get("variant"), c.get("a"), c["b"], c.get("truth"), c.get("tree"))
        members.setdefault(key, []).append(c)
    tested = []
    judged: dict[int, dict] = {id(c): {"family": len(members)} for c in own}
    for found in members.values():
        if all("p" in c for c in found):
            # a repetition not observed better cannot show better at any alpha
            shown = all(c["observed_better"] for c in found)
            tested.append((max(c["p"] for c in found) if shown else 1.0, found))
            continue
        for c in found:  # a repetition that could pass waits on the untested
            if "p" in c and c["met"] is None:
                judged[id(c)] |= {"reason": UNTESTED}
    stopped = False
    for step, (p, found) in enumerate(sorted(tested, key=lambda t: t[0])):
        threshold = rule.alpha / (len(members) - step)
        stopped = stopped or p > threshold
        for c in found:
            judged[id(c)] |= {"holm_alpha": threshold, "met": not stopped}
    return [c | judged.get(id(c), {}) for c in comparisons]


def _by_variant(rule: Criterion, comparisons: list[dict]) -> list[dict]:
    """The verdict for each variant of the subject, with the one against each
    `b`."""
    found = []
    for variant in dict.fromkeys(c["variant"] for c in comparisons):
        own = [c for c in comparisons if c["variant"] == variant]
        about = {"variant": variant, "verdict": _verdict(rule, own)}
        found.append(about | {"by_competitor": _by_competitor(rule, own)})
    return found


def _beside(rule: Criterion, comparison: dict) -> dict:
    """A margin is a share of one side's value: say which."""
    if rule.rule != "within-margin" or comparison.get("measure") != rule.measure:
        return comparison
    return comparison | {"margin": rule.margin, "margin_relative_to": comparison["b"]}


def _by_competitor(rule: Criterion, comparisons: list[dict]) -> list[dict]:
    """The verdict against each `b` alone, so that one that cannot be evaluated
    does not hide what was found against the others."""
    groups: dict[str, list[dict]] = {}
    for comparison in comparisons:
        groups.setdefault(comparison["b"], []).append(comparison)
    return [{"b": b, "verdict": _verdict(rule, found)} for b, found in groups.items()]


def evaluate(score: Score, figures: Mapping[str, dict]) -> list[dict]:
    """One entry per declared criterion, with the verdict and its numbers."""
    found = []
    for number, rule in enumerate(score.context.analysis.criterion, start=1):
        comparisons = [_beside(rule, c) for c in _judge(score, figures, rule)]
        if rule.rule == "better":
            comparisons = _holm(rule, comparisons)
        entry = {
            "criterion": number,
            "measure": rule.measure,
            "compare": rule.compare,
            "rule": rule.rule,
            "verdict": _verdict(rule, comparisons),
            "by_competitor": _by_competitor(rule, comparisons),
        }
        if rule.compare == "subject-vs-each":
            entry["by_variant"] = _by_variant(rule, comparisons)
        found.append(entry | {"comparisons": comparisons})
    return found
