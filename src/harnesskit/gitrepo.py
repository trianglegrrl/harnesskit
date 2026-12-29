"""The few git questions the lock asks. No command uses the network."""

from __future__ import annotations

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path


_FULL_HASH = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


class GitError(Exception):
    """git could not answer."""


def _run(
    root: Path, *args: str, literal: bool = True
) -> subprocess.CompletedProcess[bytes]:
    options = ["--literal-pathspecs"] if literal else []
    command = ["git", *options, "-C", str(root), *args]
    try:
        return subprocess.run(command, capture_output=True, check=False)
    except OSError as error:
        raise GitError(f"cannot run git: {error}") from None


def _output(root: Path, *args: str) -> bytes:
    done = _run(root, *args)
    if done.returncode:
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        reason = lines[0] if lines else f"git {args[0]} failed"
        raise GitError(f"{root}: {reason}")
    return done.stdout


def _names(output: bytes) -> list[str]:
    return [name for name in output.decode("utf-8", "replace").split("\0") if name]


def require_committed(root: Path, paths: Sequence[str]) -> None:
    """Fail unless every file is tracked and has no uncommitted change."""
    tracked = set(_names(_output(root, "ls-files", "-z", "--", *paths)))
    if untracked := [path for path in paths if path not in tracked]:
        raise GitError(f"not tracked by git: {', '.join(untracked)}")
    status = _names(_output(root, "status", "--porcelain", "-z", "--", *paths))
    if status:
        changed = ", ".join(entry[3:] for entry in status)
        raise GitError(f"uncommitted changes: {changed}")


def tracked(top: Path) -> list[str]:
    """The files git tracks now, relative to the repository top."""
    return _names(_output(top, "ls-files", "-z"))


def tracked_at(top: Path, commit: str) -> list[str]:
    """The files of a commit, relative to the repository top."""
    return _names(_output(top, "ls-tree", "-r", "-z", "--name-only", commit))


def head(root: Path) -> str:
    return _output(root, "rev-parse", "HEAD").decode("ascii").strip()


def top(root: Path) -> Path | None:
    """The top of the repository that holds root, if root is in one."""
    done = _run(root, "rev-parse", "--show-toplevel")
    if done.returncode:
        return None
    return Path(done.stdout.decode("utf-8", "replace").strip())


def adding_commit(root: Path, path: str) -> str | None:
    """The latest commit that added the file, if any."""
    _output(root, "rev-parse", "--git-dir")
    if _run(root, "rev-parse", "--verify", "-q", "HEAD").returncode:
        return None
    found = _output(
        root, "log", "-1", "--diff-filter=A", "--no-renames", "--format=%H", "--", path
    )
    return found.decode("ascii").strip() or None


def content_at(root: Path, commit: str, path: str) -> bytes:
    return _output(root, "cat-file", "blob", f"{commit}:./{path}")


def on_remote(root: Path, commit: str, remote: str) -> bool:
    """Whether a tracking branch of this remote, as last fetched, holds it."""
    found = _output(
        root, "for-each-ref", "--contains", commit, f"refs/remotes/{remote}/"
    )
    return bool(found.strip())


def changed_since(root: Path, commit: str) -> list[tuple[str, str]]:
    """(status, path) for every tracked file that differs from the commit and
    every untracked file that is not ignored. Call with the repository top."""
    changed = differing(root, commit)
    others = _output(root, "ls-files", "-z", "--others", "--exclude-standard")
    return changed + [("?", path) for path in _names(others)]


def differing(top: Path, commit: str) -> list[tuple[str, str]]:
    """(status, path) of the tracked files that differ from the commit,
    committed or not. Call with the repository top."""
    diff = _names(_output(top, "diff", "--name-status", "--no-renames", "-z", commit))
    return list(zip(diff[::2], diff[1::2]))


def has_commit(root: Path, name: object) -> bool:
    """Whether this is the full hash of a commit the repository holds. The name
    comes from a file, so nothing else is handed to git."""
    if not isinstance(name, str) or not _FULL_HASH.fullmatch(name):
        return False
    return not _run(root, "cat-file", "-e", f"{name}^{{commit}}").returncode


def ignored(root: Path) -> list[str]:
    """The ignored files and directories, a directory named once."""
    status = _output(root, "status", "--porcelain", "-z", "--ignored")
    return [entry[3:] for entry in _names(status) if entry.startswith("!!")]


def is_ignored(root: Path, path: Path) -> bool:
    # The slash says "a directory" of one that does not exist yet.
    done = _run(root, "check-ignore", "-q", "--", f"{path}/", literal=False)
    return done.returncode == 0  # check-ignore takes no pathspec options
