"""Load and validate harness/bench.toml and harness/truth.toml."""

from __future__ import annotations

import importlib
import sys
import tempfile
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from harnesskit import held
from harnesskit.declare_checks import NoLimit, cross_check
from harnesskit.declare_model import Bench, Truth
from harnesskit.declare_parse import parse_bench, parse_truths
from harnesskit.declare_placeholders import Unfilled, placeholders

BENCH_PATH = "harness/bench.toml"
TRUTH_PATH = "harness/truth.toml"
SOURCE_DIRS = ("", "src")


class DeclareError(Exception):
    """A declaration file is missing or is not TOML."""


@dataclass(frozen=True)
class Declarations:
    bench: Bench
    truths: tuple[Truth, ...]
    problems: tuple[str, ...]
    placeholders: tuple[str, ...]


def read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise DeclareError(f"{path}: not found") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise DeclareError(f"{path}: not valid TOML: {error}") from None


def load(root: Path) -> Declarations:
    """Read both files; problems are listed, not raised."""
    problems: list[str] = []
    bench_data = read_toml(root / BENCH_PATH)
    truth_data = read_toml(root / TRUTH_PATH)
    bench = parse_bench(bench_data, problems)
    truths = parse_truths(truth_data, problems)
    problems += cross_check(root, bench, truths)
    unfilled = [
        *placeholders(bench_data, "bench.toml"),
        *placeholders(truth_data, "truth.toml"),
        *(p for p in problems if isinstance(p, Unfilled)),
    ]
    problems = [p for p in problems if not isinstance(p, Unfilled)]
    problems = _without_the_unfilled(problems, unfilled)
    return Declarations(bench, truths, tuple(problems), tuple(unfilled))


def _without_the_unfilled(problems: list[str], unfilled: list[str]) -> list[str]:
    """A sample_files or a no-call limit still to be written is a placeholder,
    not also missing."""
    open_ = _owners(unfilled, "sample_files ")
    limits = _owners(unfilled, "max_no_call = ")
    return [
        p
        for p in problems
        if not (": needs sample_files " in p and p.partition(": ")[0] in open_)
        and not (isinstance(p, NoLimit) and _awaited(p, limits))
    ]


def _owners(unfilled: list[str], key: str) -> set[str]:
    """The tables with a placeholder under this key; its text is not searched."""
    parts = (p.partition(": ") for p in unfilled)
    return {owner for owner, _, rest in parts if rest.startswith(key)}


def _awaited(problem: NoLimit, limits: set[str]) -> bool:
    owners = (f"config {problem.config}", f"analysis {problem.analysis}")
    return any(owner in limits for owner in owners)


def for_a_pilot(problems: tuple[str, ...]) -> list[str]:
    """The problems that stop an unscored run: all but a missing no-call limit."""
    return [p for p in problems if not isinstance(p, NoLimit)]


def parser_source(root: Path, parser: str) -> Path | None:
    """The file under the project root that defines `module:function`."""
    module = parser.partition(":")[0].split(".")
    for base in SOURCE_DIRS:
        stem = root.joinpath(base, *module)
        # the order Python resolves them in: a package before a module
        for candidate in (stem / "__init__.py", stem.with_name(f"{stem.name}.py")):
            if candidate.is_file():
                return candidate
    return None


def _forget(root: Path, names: set[str]) -> None:
    for name in names:
        origin = getattr(sys.modules[name], "__file__", None)
        if origin is None or Path(origin).is_relative_to(root):
            del sys.modules[name]


@contextmanager
def importing_from(root: Path) -> Iterator[None]:
    """Make the project importable, then forget what was imported from it."""
    path, modules = list(sys.path), set(sys.modules)
    bytecode, prefix = sys.dont_write_bytecode, sys.pycache_prefix
    # nothing cached beside a source is read: what is judged is what runs
    cache = tempfile.TemporaryDirectory(prefix="hk-pyc-")
    sys.dont_write_bytecode, sys.pycache_prefix = True, cache.name
    sys.path[:0] = [str(root / base) for base in SOURCE_DIRS]
    importlib.invalidate_caches()
    try:
        yield
    finally:
        try:
            held.check()
        finally:
            sys.path[:] = path
            sys.dont_write_bytecode, sys.pycache_prefix = bytecode, prefix
            cache.cleanup()
            _forget(root, set(sys.modules) - modules)


def import_function(module: str, function: str) -> object:
    """Call inside importing_from(root)."""
    return getattr(importlib.import_module(module), function, None)


def named_functions(bench: Bench) -> Iterator[tuple[str, str]]:
    for tool in bench.tools:
        if tool.status == "run":
            yield f"tool {tool.id}", tool.parser
    for tree in bench.trees:
        yield f"tree {tree.id}", tree.mapping


def import_problem(root: Path, parser: str) -> str | None:
    """Why `module:function` cannot be had; runs the module."""
    module, _, function = parser.partition(":")
    if parser_source(root, parser) is None:
        return "no source file under the project root"
    try:
        with importing_from(root):
            found = import_function(module, function)
    except held.UnheldImport:
        raise
    except Exception as error:  # project code may raise anything on import
        return f"{type(error).__name__}: {error}"
    return None if callable(found) else f"{module} has no function {function}"


def check(root: Path) -> list[str]:
    """Every problem in the declarations; placeholders are listed apart. Reads
    files only: no code of the project runs."""
    return list(load(root).problems)
