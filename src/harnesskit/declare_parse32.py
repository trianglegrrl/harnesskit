"""The tables draft 3.2 added: pass marks, converters, built-in trees."""

from __future__ import annotations

import dataclasses
from dataclasses import fields

from harnesskit import declare_model as model
from harnesskit.declare_placeholders import is_placeholder
from harnesskit.declare_read import Table

# A count of samples or pairs, compared pair by pair; the rest are figures.
PAIRED = ("pair-conflicts", "conflicts", "exact", "no-call", "unplaceable", "failed")
MEASURES = (*PAIRED, "detail", "wall_s", "cpu_s", "peak_mb")
TERMS_STATES = ("cleared", "approval-pending")


def keys(kind: type, but: tuple[str, ...] = ()) -> tuple[str, ...]:
    """The keys of a table are the fields of its dataclass."""
    return tuple(f.name for f in fields(kind) if f.name not in but)


def choice(table: Table, key: str, choices: tuple[str, ...], required: bool) -> str:
    value = table.text(key, required=required)
    if value and value not in choices:
        *first, last = (f"'{choice}'" for choice in choices)
        named = f"{', '.join(first)} or {last}" if first else last
        table.problem(f"'{key}' must be {named}")
    return value


def terms_state(table: Table) -> str:
    return choice(table, "terms_state", TERMS_STATES, False) or "cleared"


def _rule(table: Table) -> dict[str, object]:
    """The rule and the numbers it and the test need."""
    rule = choice(table, "rule", ("not-worse", "within-margin", "better"), True)
    better = rule == "better"
    test = choice(table, "test", ("mcnemar-exact",), better)
    margin = table.number("margin", required=rule == "within-margin", below=None)
    alpha = table.number("alpha", required=bool(test) or better, below=1)
    # several tests of one criterion are corrected together, and it says how
    correction = choice(table, "correction", ("holm",), better)
    if correction and rule and not better:
        table.problem("'correction' is only for the rule 'better'")
    found = {"rule": rule, "test": test, "margin": margin, "alpha": alpha}
    return found | {"correction": correction}


def criterion(table: Table) -> model.Criterion:
    table.only(*keys(model.Criterion))
    compare = choice(table, "compare", ("subject-vs-each", "config-vs-config"), True)
    between = compare == "config-vs-config"
    measure = choice(table, "measure", MEASURES, True)
    guard = table.strings("guard")
    for name in guard:
        if name not in MEASURES:
            table.problem(f"'guard' names unknown measure '{name}'")
    rules = _rule(table)
    if rules["rule"] == "better" and measure and measure in guard:
        # better already means not worse, and its tests are counted by measure
        table.problem(
            "'guard' may not name the criterion's own measure where the rule "
            "is 'better'"
        )
    if rules["test"] and measure and measure not in PAIRED:
        table.problem(f"'test' needs a measure counted per sample, not {measure}")
    return model.Criterion(
        measure=measure,
        compare=compare,
        a=table.text("a", required=between),
        b=table.text("b", required=between),
        guard=guard,
        **rules,
    )


def criteria(table: Table, problems: list[str]) -> tuple[model.Criterion, ...]:
    value = table.data.get("criterion", [])
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        table.problem("'criterion' must be an array of tables")
        return ()
    return tuple(
        criterion(Table(item, f"{table.where}: criterion #{number}", problems))
        for number, item in enumerate(value, start=1)
    )


def converter(table: Table) -> model.Converter:
    table.only(*keys(model.Converter))
    return model.Converter(
        id=table.text("id"),
        artefact=table.artefact(),
        runtime=table.text("runtime", required=False),
        terms=table.text("terms"),
        terms_state=terms_state(table),
        version_cmd=table.strings("version_cmd"),
        settings_source=table.text("settings_source"),
        run=table.strings("run", required=True),
        timeout_s=table.count("timeout_s", required=False),
        resources=table.resources(),
    )


def built_in(table: Table) -> tuple[str, str] | None:
    """(tool, resource) when a tree's artefact points inside a tool."""
    value = table.data.get("artefact")
    if not isinstance(value, dict) or "tool" not in value:
        return None
    inner = Table(value, f"{table.where}: artefact", table.problems)
    inner.only("tool", "resource")
    return inner.text("tool"), inner.text("resource")


def resolve(
    tree: model.Tree, tools: tuple[model.Tool, ...], problems: list[str]
) -> model.Tree:
    """Give a built-in tree the artefact of the tool's resource."""
    if not tree.built_in:
        return tree
    tool_id, resource = tree.built_in
    if is_placeholder(tool_id) or is_placeholder(resource) or not tool_id:
        return tree
    tool = next((t for t in tools if t.id == tool_id), None)
    if tool is None:
        problems.append(f"tree {tree.id}: tool '{tool_id}' is not declared")
        return tree
    found = next((r for r in tool.resources if r.id == resource), None)
    if found is None:
        problems.append(
            f"tree {tree.id}: tool '{tool_id}' has no resource '{resource}'"
        )
        return tree
    return dataclasses.replace(tree, artefact=found.artefact)
