"""Strings that are empty or begin with "TODO": drafted, not yet declared."""

from __future__ import annotations

from collections.abc import Iterator

# A truth entry may leave these empty when its kind does not need them.
_MAY_BE_EMPTY = ("shares_reason", "pairs")


class Unfilled(str):
    """A placeholder found while reading: a required list that is empty."""


def is_placeholder(value: object) -> bool:
    return isinstance(value, str) and (not value.strip() or value.startswith("TODO"))


def _walk(value: object, where: str, path: str) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            if not (key in _MAY_BE_EMPTY and inner == ""):
                yield from _walk(inner, where, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for number, inner in enumerate(value):
            yield from _walk(inner, where, f"{path}[{number}]")
    elif is_placeholder(value):
        yield f'{where}: {path} = "{value}"'


def placeholders(data: dict, file: str) -> Iterator[str]:
    """Each placeholder, named by its table and key."""
    for key, value in data.items():
        if key == "analysis" and isinstance(value, dict):
            for name, table in value.items():
                yield from _walk(table, f"analysis {name}", "")
        elif isinstance(value, list) and all(isinstance(v, dict) for v in value):
            for number, table in enumerate(value, start=1):
                yield from _walk(table, f"{key} {table.get('id', f'#{number}')}", "")
        else:
            yield from _walk({key: value}, file, "")
