"""What a token of a command refers to, once every value is in it (see
pipeline); one that cannot be classified is refused."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

_SCRIPTS = (".py", ".r", ".sh", ".pl", ".jar", ".rb", ".js", ".lua", ".awk")
_URL = re.compile(r"[a-z][a-z0-9+.-]+://", re.IGNORECASE)
_LIST_SEPARATORS = re.compile(r"[:;,]")
# a bare name with one of these is a file, which must exist to be classified
_DATA = (".txt", ".tsv", ".csv", ".json", ".yaml", ".yml", ".toml", ".xml", ".cfg")
_DATA += (".conf", ".ini", ".vcf", ".bcf", ".bam", ".cram", ".fasta", ".fa", ".fastq")
_DATA += (".fq", ".gz", ".zip", ".tar", ".bed", ".pkl", ".npz", ".h5", ".so", ".tree")


@dataclass(frozen=True)
class Reference:
    """The repository path a token names, or why it cannot be trusted."""

    path: str | None
    problem: str


_NOTHING = Reference(None, "")


def _refused(why: str) -> Reference:
    return Reference(None, why)


def _script(text: str) -> bool:
    return Path(text).suffix.lower() in _SCRIPTS


def _pathlike(root: Path, text: str) -> bool:
    if not text:
        return False
    return "/" in text or _script(text) or os.path.lexists(root / text)


def plain(path: str) -> bool:
    """Whether an absolute path is written the one way there is to write it."""
    return not path.startswith("//") and path == os.path.normpath(path)


def beyond(text: str) -> str:
    """What the part of a path after one of our places may not hold, or ""."""
    if _LIST_SEPARATORS.search(text):  # it would pass for one path and hide others
        return "a list separator"
    return "'..'" if ".." in text.split("/") else ""


def _ours(root: Path, target: str) -> Reference | None:
    """The one reading of the text of a path: None when it is no path of the
    repository, else its name below the root. A path of ours is written plainly
    and goes through no link; anything else is refused, not interpreted."""
    top, absolute = str(root), target.startswith("/")
    written = target if absolute else f"{top}/{target}"
    if not absolute and not os.path.lexists(written):
        return None
    real = os.path.realpath(written)
    named = written == top or written.startswith(f"{top}/")
    if not (named or real == top or real.startswith(f"{top}/")):
        return None
    if written == top:
        return _refused("it names the whole repository")
    if not named:
        return _refused("another name for a path of the repository: name it below it")
    rel = written[len(top) + 1 :]
    if beyond(rel):
        return _refused("a list of paths")
    if real == written:
        return Reference(rel, "")
    if not real.startswith(f"{top}/"):
        return _refused("a link leading outside the repository")
    return _refused("a path through a link: name the file the link points to")


def _unplain(root: Path, target: str) -> bool:
    """An absolute path, or one into the repository, not written plainly."""
    if target.startswith("/"):
        return not plain(target)
    short = os.path.normpath(target)
    return short != target and (_script(target) or os.path.lexists(root / short))


def _plain(root: Path, target: str) -> Reference:
    """A token, or an option's value, with no template in it."""
    if target in ("", ".", "./"):
        return _NOTHING
    if _URL.match(target):
        return (
            _refused("a file: URL") if target.lower().startswith("file:") else _NOTHING
        )
    if ".." in target.split("/"):
        return _refused("it leaves its directory with '..'")
    if _unplain(root, target):
        return _refused("write the path in its plain form")
    if found := _ours(root, target):
        return found
    pieces = _LIST_SEPARATORS.split(target)
    if len(pieces) > 1 and any(_pathlike(root, p) for p in pieces):
        return _refused("a list of paths")
    if target[0] in "@<" and _pathlike(root, target[1:]):
        return _refused("arguments read from a file")
    if "/" in target and _script(target) and not target.startswith("/"):
        return Reference(target, "")  # a script that is not there
    if "/" not in target and Path(target).suffix.lower() in _SCRIPTS + _DATA:
        return _refused("it cannot be classified: there is no such file")
    return _NOTHING


def split_option(root: Path, token: str) -> tuple[str, str]:
    """("--name=", value) for an attached value, else ("", token)."""
    if "=" in token and not os.path.lexists(root / token):
        name, _, value = token.partition("=")
        return f"{name}=", value
    return "", token


def _classify(root: Path, token: str) -> Reference:
    name, target = split_option(root, token)
    if name and _pathlike(root, name[:-1]):
        return _refused("a path in the name of an option")
    if not name and token.startswith("-"):
        if "/" in token or _script(token):
            return _refused("a value attached to a short option")
        if len(token) > 2 and token[1] != "-" and os.path.lexists(root / token[2:]):
            return _refused("a value attached to a short option")
        return _NOTHING
    return _plain(root, target)


def classify(root: Path, token: str) -> Reference:
    """What one token, with its values already in it, refers to."""
    try:
        return _classify(root.resolve(), token)
    except (OSError, ValueError) as error:
        return _refused(f"it cannot be examined ({error})")
