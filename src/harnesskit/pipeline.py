"""The one way from a declared command to an argv, for the checks, the lock and
the run alike: put every value in, classify what results, run exactly that.
Nothing is expanded after it has been classified."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from harnesskit import templates, tokens
from harnesskit.declare_model import Artefact

# the values that name a place the kit makes; artefact_dir is a declared one
_KIT = ("input", "output", "work", "install")
_NOT_YET = Path("/hk-not-yet-known")


class UnresolvedError(Exception):
    """A command has a token whose meaning is not known."""


@dataclass(frozen=True)
class Rules:
    """What a command may start: the declared launchers, with the options each
    may take before its program, and the hashed files of the repository."""

    launchers: Mapping[str, tuple[str, ...]]
    hashed: frozenset[str]


@dataclass(frozen=True)
class Built:
    argv: tuple[str, ...]  # what is executed, unchanged
    paths: tuple[str, ...]  # the repository files and folders it names
    problems: tuple[str, ...]


@dataclass(frozen=True)
class _Token:
    raw: str  # as declared
    text: str  # as executed
    kit: str  # the kit's place it begins with, or ""
    paths: tuple[str, ...] = ()
    problems: tuple[str, ...] = ()


def unknown() -> dict[str, Path]:
    """Stand-ins at check time for the places the kit will make."""
    return {name: _NOT_YET / name for name in _KIT}


def artefact_dir(root: Path, artefact: Artefact) -> Path:
    path = root / artefact.path
    directory = artefact.manifest or artefact.manifest_awaited
    return path if directory else path.parent


def _substitute(raw: str, values: Mapping[str, object]) -> tuple[str, list[str]]:
    missing = [n for n in templates.names(raw) if values.get(n) is None]
    problems = [f"no value for '{name}'" for name in missing]

    def put(match):
        value = values.get(match[1])
        return match[0] if value is None else str(value)

    return templates.PATTERN.sub(put, raw), problems


def _kit_of(raw: str) -> tuple[str, str]:
    """(the kit value a token or its option value begins with, or "", why the
    token cannot be understood). The place is not known at check time, so a
    path may only start there, never contain it."""
    value = raw.partition("=")[2] if "=" in raw else raw
    named = [n for n in templates.names(raw) if n in _KIT]
    if not named:
        return "", ""
    start = f"{{{named[0]}}}"
    if len(named) > 1 or not value.startswith(start):
        return "", f"the value of '{named[0]}' is inside a path, or other text"
    return named[0], ""


def _leaves(raw: str, text: str, kit: str, values: Mapping[str, object]) -> str:
    """Why the substituted token does not stay in the kit's place, or "". Judged
    after substitution: a value can climb as well as the text can."""
    name = _substitute(raw.partition("=")[0], values)[0] + "=" if "=" in raw else ""
    suffix = text[len(name) + len(str(values[kit])) :]
    if held := tokens.beyond(suffix):
        return f"{held} after '{{{kit}}}'"
    if kit in ("work", "install") and suffix and not suffix.startswith("/"):
        return f"'{{{kit}}}' extended into the name of something beside it"
    if not tokens.plain(text[len(name) :]):
        return "write the path in its plain form"
    return ""


def _rooted(root: Path, text: str) -> str:
    """A relative repository path made absolute: the child runs elsewhere."""
    name, target = tokens.split_option(root, text)
    found = tokens.classify(root, text)
    there = found.path and os.path.lexists(root / found.path)
    if found.problem or not there or target.startswith("/"):
        return text
    return f"{name}{root / found.path}"


def _token(root: Path, raw: str, values: Mapping[str, object]) -> _Token:
    text, problems = _substitute(raw, values)
    kit, why = _kit_of(raw)
    if kit and not why and values.get(kit) is not None:
        why = _leaves(raw, text, kit, values)
    if why:
        problems.append(why)
    if kit:  # a place the kit makes: nothing in the checkout to judge
        name = text.partition("=")[0] if "=" in raw else ""
        if name and tokens.classify(root, name).path:
            problems.append("a path in the name of an option")
        return _Token(raw, text, kit, (), tuple(problems))
    if any(p.startswith("no value for") for p in problems):
        return _Token(raw, text, "", (), tuple(problems))  # nothing to judge yet
    final = _rooted(root, text)
    found = [tokens.classify(root, each) for each in dict.fromkeys((text, final))]
    problems += [f.problem for f in found if f.problem]
    paths = tuple(f.path for f in found[-1:] if f.path)
    return _Token(raw, final, "", paths, tuple(dict.fromkeys(problems)))


def _starts_hashed(
    root: Path, token: _Token, values: Mapping[str, object], rules: Rules
) -> bool:
    """Whether executing this executes something whose hash is checked."""
    if token.raw.startswith("-") or tokens.split_option(root, token.raw)[0]:
        return False  # an option is not a program, whatever its value names
    if token.kit:
        if token.kit != "install" or values.get("install") is None:
            return False
        # written plainly, or refused already
        return token.text.startswith(f"{values['install']}/")
    if not token.paths or (root / token.paths[0]).is_dir():
        return False
    return templates.within(token.paths[0], rules.hashed)


def _program_problem(
    root: Path, found: list[_Token], values: Mapping, rules: Rules
) -> str:
    name, position = found[0].text, 0
    if name in rules.launchers:
        position, listed = 1, rules.launchers[name]
        while position < len(found) and found[position].text in listed:
            position += 1
        if position == len(found):
            return f"launcher {name} with no program to run"
    program = found[position]
    hashed = _starts_hashed(root, program, values, rules)
    after_jar = found[position - 1].text == "-jar" or program.text.endswith(".java")
    if position and name == "java" and not after_jar:
        return "launcher java needs -jar before its program"
    if hashed or any(p.startswith("no value for") for p in program.problems):
        return ""  # refused already, for the token itself
    if position:
        return (
            f"'{program.raw}' after launcher {name}, neither an option listed "
            "for it nor a hashed file"
        )
    return (
        f"a first token '{program.raw}' that is not a hashed file, under "
        "{install}, or a declared launcher"
    )


def build(
    root: Path,
    command: Iterable[str],
    values: Mapping[str, object],
    rules: Rules,
    which: Callable[[str], str] | None = None,
) -> Built:
    """`values` holds None, or nothing, for what has no value. With `which`, a
    launcher's name becomes its path."""
    root = root.resolve()
    found = [_token(root, str(raw), values) for raw in command]
    if not found:
        return Built((), (), ())
    name = found[0].text
    launched = name in rules.launchers
    argv = [token.text for token in found]
    problems = []
    if launched:  # a launcher is a name on PATH, not a file of the checkout
        found[0] = _Token(found[0].raw, name, "")
        argv[0] = which(name) if which else name
    if problem := _program_problem(root, found, values, rules):
        problems.append(problem)
    problems += [f"'{t.raw}': {p}" for t in found for p in t.problems]
    paths = dict.fromkeys(path for token in found for path in token.paths)
    return Built(tuple(argv), tuple(paths), tuple(problems))


def paths(
    root: Path, command: Iterable[str], values: Mapping[str, object]
) -> list[str]:
    """The repository files and folders a command names. A token that cannot
    be understood, for want of a value or otherwise, would name nothing: that
    is an error here."""
    built = build(root, command, values, Rules({}, frozenset()))
    for problem in built.problems:
        if problem.startswith("'"):  # about a token, not about what may start
            raise UnresolvedError(f"{problem}: what it names is not known")
    return list(built.paths)


def launcher_name(command: Iterable[str], values: Mapping[str, object]) -> str:
    first = next(iter(command), "")
    return _substitute(str(first), values)[0]
