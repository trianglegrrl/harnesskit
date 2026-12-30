"""Read typed fields from TOML tables, collecting every problem."""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType

from harnesskit.declare_model import Artefact, Resource
from harnesskit.declare_placeholders import Unfilled, is_placeholder

_SHA256 = re.compile(r"[0-9a-f]{64}")


class Table:
    """One TOML table; a bad field is recorded and read as empty."""

    def __init__(self, data: dict, where: str, problems: list[str]):
        self.data = data
        self.where = where
        self.problems = problems

    def problem(self, message: str) -> None:
        self.problems.append(f"{self.where}: {message}")

    def only(self, *keys: str) -> None:
        """Report every other key, so that a misspelt one declares nothing."""
        for key in self.data:
            if key not in keys:
                self.problem(f"unknown key '{key}'")

    def _get(self, key: str, required: bool) -> object:
        """The value; a placeholder reads as unset and is reported elsewhere."""
        value = self.data.get(key)
        if is_placeholder(value):
            return None
        if isinstance(value, list) and value:
            kept = [v for v in value if not is_placeholder(v)]
            return kept or None
        if value is None or value == []:
            if required and value == []:
                self.problems.append(Unfilled(f"{self.where}: {key} = []"))
            elif required:
                self.problem(f"'{key}' is required")
            return None
        return value

    def need(self, key: str) -> str:
        """A string that is needed here; "" or "TODO" counts as a placeholder
        only where it is listed as one."""
        value = self.text(key, required=False)
        if not value and self.data.get(key) in (None, ""):
            self.problem(f"'{key}' is required")
        return value

    def text(self, key: str, required: bool = True) -> str:
        value = self._get(key, required)
        if value is None or isinstance(value, str):
            return value or ""
        self.problem(f"'{key}' must be a string")
        return ""

    def strings(self, key: str, required: bool = False) -> tuple[str, ...]:
        value = self._get(key, required)
        if value is None:
            return ()
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            return tuple(value)
        self.problem(f"'{key}' must be a list of strings")
        return ()

    def flag(self, key: str, required: bool = True) -> bool:
        value = self._get(key, required)
        if isinstance(value, bool):
            return value
        if value is not None:
            self.problem(f"'{key}' must be true or false")
        return False

    def count(self, key: str, required: bool = True) -> int | None:
        value = self._get(key, required)
        if value is None:
            return None
        if type(value) is int and value > 0:
            return value
        self.problem(f"'{key}' must be a whole number above 0")
        return None

    def numbers(self, key: str, whole: bool, required: bool) -> tuple:
        value = self._get(key, required)
        if value is None:
            return ()
        kinds = (int,) if whole else (int, float)
        if isinstance(value, list) and value:
            if all(type(v) in kinds and v >= 0 for v in value):
                return tuple(value)
        kind = "whole numbers" if whole else "numbers"
        self.problem(f"'{key}' must be a list of {kind}")
        return ()

    def number(self, key: str, required: bool, below: float | None) -> float | None:
        """A number of 0 or more, at most `below` if that is given."""
        value = self._get(key, required)
        if value is None:
            return None
        if type(value) in (int, float) and value >= 0:
            if below is None or value <= below:
                return float(value)
        limit = "" if below is None else f" to {below}"
        self.problem(f"'{key}' must be a number from 0{limit}")
        return None

    def pairs(self, key: str, required: bool) -> tuple[tuple[str, str], ...]:
        value = self._get(key, required)
        if value is None:
            return ()
        two = isinstance(value, list) and all(
            isinstance(v, list) and len(v) == 2 for v in value
        )
        if not (two and all(isinstance(n, str) for v in value for n in v)):
            self.problem(f"'{key}' must be a list of pairs")
            return ()
        return tuple((a, b) for a, b in value if not any(map(is_placeholder, (a, b))))

    def mapping(self, key: str) -> Mapping[str, object]:
        """A table whose keys are free, such as the values of a template."""
        table = self.table(key)
        return MappingProxyType(dict(table.data) if table else {})

    def share(self, key: str) -> float | None:
        value = self._get(key, False)
        if value is None:
            return None
        if type(value) in (int, float) and 0 <= value <= 1:
            return float(value)
        self.problem(f"'{key}' must be a number from 0 to 1")
        return None

    def location(self, extra: tuple[str, ...] = ()) -> Artefact:
        """path with exactly one of sha256 and manifest."""
        self.only("path", "sha256", "manifest", *extra)
        path, sha256 = self.text("path"), self.text("sha256", required=False)
        manifest = self.text("manifest", required=False)
        if ("sha256" in self.data) == ("manifest" in self.data):
            self.problem("needs a 'sha256' or a 'manifest', not both")
        if sha256 and not _SHA256.fullmatch(sha256):
            self.problem("'sha256' must be 64 lower-case hex digits")
        url = self.text("url", required=False) if "url" in extra else ""
        awaited = is_placeholder(self.data.get("manifest"))
        return Artefact(path, sha256, url, manifest, manifest_awaited=awaited)

    def artefact(self, required: bool = True, url: bool = False) -> Artefact | None:
        value = self._get("artefact", required)
        if value is None:
            return None
        if not isinstance(value, dict):
            self.problem("'artefact' must be a table with path and sha256")
            return None
        inner = Table(value, f"{self.where}: artefact", self.problems)
        return inner.location(("url",) if url else ())

    def resources(self) -> tuple[Resource, ...]:
        value = self._get("resources", False)
        if value is None:
            return ()
        if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
            self.problem("'resources' must be a list of tables")
            return ()
        found = []
        for number, item in enumerate(value, start=1):
            where = f"{self.where}: resource {item.get('id', f'#{number}')}"
            inner = Table(item, where, self.problems)
            found.append(Resource(inner.text("id"), inner.location(("id",))))
        return tuple(found)

    def table(self, key: str) -> Table | None:
        value = self.data.get(key)
        if value is None:
            return None
        if isinstance(value, dict):
            return Table(value, f"{self.where}: {key}", self.problems)
        self.problem(f"'{key}' must be a table")
        return None


def rows(data: dict, key: str, label: str, problems: list[str]) -> list[Table]:
    """The tables of an array such as [[tool]], each named by its id."""
    value = data.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        problems.append(f"'{key}' must be an array of tables ([[{key}]])")
        return []
    return [
        Table(item, f"{label} {item.get('id', f'#{number}')}", problems)
        for number, item in enumerate(value, start=1)
    ]
