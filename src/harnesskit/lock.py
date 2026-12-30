"""Add and verify locks (SPEC section 2)."""

from __future__ import annotations

import dataclasses
import datetime
import json
import os
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from harnesskit import (
    held,
    cleantree,
    codecheck,
    artefacts,
    commands,
    declare,
    gitrepo,
    hashing,
    install,
)
from harnesskit import methodlog
from harnesskit import lockcompare, pairing, protocol, repocode, sincelock
from harnesskit import truthsets
from harnesskit import measure
from harnesskit.cleantree import LOCK_DIR
from harnesskit.declare_model import Analysis, Bench
from harnesskit.lockcompare import LockError

_NAME = re.compile(r"([A-Za-z0-9][A-Za-z0-9_-]*)(?:\.([1-9]\d*))?")


@dataclass(frozen=True)
class Verification:
    name: str
    protocol_changes: tuple[str, ...]
    subject_changes: tuple[str, ...]
    version: str  # "declared", "checked" or "not checked"
    pushed: bool

    @property
    def changes(self) -> tuple[str, ...]:
        return (
            *(f"protocol: {name}" for name in self.protocol_changes),
            *(f"subject: {name}" for name in self.subject_changes),
        )

    @property
    def summary(self) -> str:
        if self.protocol_changes and self.subject_changes:
            return "protocol and subject"
        if self.protocol_changes:
            return "protocol only"
        return "subject only" if self.subject_changes else "ok"


@contextmanager
def _lock_errors() -> Iterator[None]:
    try:
        yield
    except (
        gitrepo.GitError,
        protocol.ProtocolError,
        hashing.HashError,
        measure.IsolationError,
        held.UnheldImport,
        truthsets.TruthError,
    ) as error:
        raise LockError(str(error)) from None


def _split(name: str) -> tuple[str, int | None]:
    match = _NAME.fullmatch(name)
    if not match:
        raise LockError(f"'{name}' is not a lock name (<analysis> or <analysis>.<n>)")
    return match[1], int(match[2]) if match[2] else None


def _rel(analysis: str, sequence: int) -> str:
    suffix = "" if sequence == 1 else f".{sequence}"
    return f"{LOCK_DIR}/{analysis}{suffix}.json"


def _latest(root: Path, analysis: str) -> int:
    pattern = re.compile(rf"{re.escape(analysis)}(?:\.([1-9]\d*))?\.json")
    matches = (pattern.fullmatch(p.name) for p in (root / LOCK_DIR).glob("*.json"))
    return max((int(m[1] or 1) for m in matches if m), default=0)


def _existing(root: Path, name: str) -> tuple[str, int]:
    """The analysis and number of a lock on disk; the latest if unnumbered."""
    analysis, sequence = _split(name)
    sequence = sequence or _latest(root, analysis)
    if not sequence or not (root / _rel(analysis, sequence)).is_file():
        raise LockError(f"no lock named {name} in {LOCK_DIR}")
    return analysis, sequence


def _read(path: Path) -> dict:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        parts = record["protocol"]
        for key in ("files", *(name for name, _ in lockcompare.ARTEFACT_PARTS)):
            dict(parts[key])
        str(parts["hash"]), str(parts["method_log"]), str(record["analysis"])
        for key in ("hash", "id", "version", "artefact_sha256"):
            str(record["subject"][key])
        list(record["subject"]["version_cmd"]), list(record["log_entries"])
    except (ValueError, KeyError, TypeError) as error:
        raise LockError(f"{path}: not a lock file ({error!r})") from None
    return record


def _declared(root: Path, analysis: str) -> Analysis:
    """The analysis, after both checks pass."""
    loaded = declare.load(root)
    if loaded.problems:
        raise LockError(
            f"hk bench check finds {len(loaded.problems)} problem(s), "
            f"first: {loaded.problems[0]}"
        )
    if loaded.placeholders:
        raise LockError(
            f"{len(loaded.placeholders)} placeholder(s) left to fill, "
            f"first: {loaded.placeholders[0]}"
        )
    if not loaded.bench.remote:
        raise LockError("bench.toml needs [project] remote, the shared remote")
    found = [a for a in loaded.bench.analyses if a.id == analysis]
    if not found:
        raise LockError(f"analysis '{analysis}' is not declared in bench.toml")
    if problems := methodlog.check(root):
        raise LockError(
            f"hk log check finds {len(problems)} problem(s), first: {problems[0]}"
        )
    return found[0]


def _next_sequence(root: Path, name: str, analysis: str, asked: int | None) -> int:
    latest = _latest(root, analysis)
    if asked is None and latest == 0:
        return 1
    if asked == latest + 1:
        return asked
    raise LockError(
        f"cannot add {name}: a lock is written once and numbers follow on. Add a "
        f"METHOD_LOG.md entry, then run: hk lock add {analysis}"
        f"{f'.{latest + 1}' if latest else ''}"
    )


def _log_entries(root: Path, analysis: str, sequence: int) -> tuple[int, ...]:
    numbers = methodlog.entry_numbers(methodlog.read_log(root), analysis)
    if not numbers:
        raise LockError(f"no METHOD_LOG.md entry for {analysis}")
    if sequence > 1:
        previous = _read(root / _rel(analysis, sequence - 1))["log_entries"]
        if not set(numbers) - set(previous):
            raise LockError(
                f"{analysis}.{sequence} needs a new METHOD_LOG.md entry for "
                f"{analysis}; if only the tool under test changed, run: "
                f"hk lock add --subject {analysis}"
            )
    return numbers


def _same_protocol(previous: dict, parts: protocol.Protocol, analysis: str) -> None:
    """A --subject successor may change nothing but the subject."""
    now = protocol.as_record(parts)
    if previous["hash"] != now["hash"]:
        changes = ", ".join(lockcompare.protocol_changes(previous, now, analysis))
        raise LockError(
            f"--subject refused, the protocol differs from the last lock: {changes}. "
            "Add a METHOD_LOG.md entry and a lock without --subject."
        )


def _import_code(
    root: Path,
    bench: Bench,
    analysis: Analysis,
    parts: protocol.Protocol,
    code: Mapping[str, str],
) -> dict[str, list[str]]:
    """Runs the project's parser modules, which are committed and hashed, and
    only where no untracked module could be taken for one of them. Returns the
    project's files they import, by the hash that holds each."""
    if strays := cleantree.importable(root, parts.files, (), bench.ignore_dirs):
        raise LockError(f"not tracked by git: {', '.join(strays[:5])}")
    with held.holding(root, frozenset(parts.files) | frozenset(code)) as seen:
        if problems := codecheck.failures(root, bench, analysis):
            raise LockError("; ".join(problems))
    found = {
        "protocol": sorted(seen & set(parts.files)),
        "subject": sorted(seen & set(code)),
    }
    if bench.scoring_code_frozen and found["subject"]:
        raise LockError(
            f"{', '.join(found['subject'])}: imported by scoring and in the subject "
            "hash, with scoring_code_frozen set: move it under protocol_code or "
            "list it in protocol_files"
        )
    return found


def left_out(path: Path) -> list[str]:
    """The code files a lock names as left out of both hashes."""
    return list(_read(path).get("not_subject_code", {}).get("files", []))


def scoring_warnings(path: Path) -> list[str]:
    """For each file that scoring imports and the protocol does not freeze."""
    return [
        f"scoring imports {name}, which is in the subject hash: a new subject "
        "version can change how calls are parsed; move it under protocol_code or "
        "list it in protocol_files to freeze it"
        for name in _read(path)["scoring_imports"]["subject"]
    ]


def _unevaluable(bench: Bench, analysis: Analysis, named: tuple) -> list:
    used = [(found.truth, found.dataset) for found in named]
    return pairing.unevaluable(bench, analysis, used, "named in the method log ")


def criterion_warnings(root: Path, name: str) -> list[str]:
    """Comparisons of a locked analysis that could never be made, where others
    of the same criterion can: the lock is written, and the export will say
    "cannot be evaluated" for the criterion as a whole."""
    root = root.resolve()
    analysis_id, _ = _split(name)
    loaded = declare.load(root)
    analysis = next(a for a in loaded.bench.analyses if a.id == analysis_id)
    named = ()
    if analysis.scoring_trees:
        entries = list(methodlog.entry_numbers(methodlog.read_log(root), analysis.id))
        named = truthsets.named_by_log(
            root, analysis.id, loaded.bench, loaded.truths, entries
        )
    return [
        f"{line}: the criterion as a whole can never be met; the export gives "
        "the verdict against each other tool"
        for line in _unevaluable(loaded.bench, analysis, named)
        if not line.whole
    ]


def _check_scorable(
    root: Path,
    bench: Bench,
    analysis: Analysis,
    truths: tuple,
    log: str,
    successor: bool,
) -> None:
    """What scoring would refuse in the declaration is refused here: after the
    scored run, its repair changes the protocol and the run is done again."""
    named = ()
    if analysis.scoring_trees:
        entries = list(methodlog.entry_numbers(log, analysis.id))
        named = truthsets.named_by_log(root, analysis.id, bench, truths, entries)
        if not named:
            raise LockError(f"no truth is named in the method log for {analysis.id}")
        if analysis.canary_conflict_floor is None:
            raise LockError("the analysis declares no canary_conflict_floor")
    if successor:  # the protocol is the one already locked: nothing to repair
        return
    never = [line for line in _unevaluable(bench, analysis, named) if line.whole]
    if never:
        raise LockError(
            f"{never[0]}: no comparison of this criterion could ever be met "
            f"({len(never)} such line(s)); declare what is missing or remove it"
        )


def _build(
    root: Path, analysis: Analysis, previous: dict | None
) -> tuple[protocol.Protocol, dict, dict, list[str]]:
    """The protocol, the subject record, what scoring imports and the code left
    out of both hashes; refused unless sound and committed."""
    loaded = declare.load(root)
    bench, subject = loaded.bench, loaded.bench.subject
    # The current log, here and in `add`: these are the entries being locked.
    # Every later reader takes only the numbers the lock recorded.
    log = methodlog.read_log(root)
    parts = protocol.collect(root, bench, analysis, log, loaded.truths)
    if missing := [k for k, v in parts.files.items() if v == protocol.MISSING]:
        raise LockError(f"protocol files are missing: {', '.join(missing)}")
    if previous:
        _same_protocol(previous, parts, analysis.id)
    owned = [subject.artefact, *(r.artefact for r in subject.resources)]
    if differs := [p for a in owned for p in artefacts.problems(root, a)]:
        raise LockError(
            f"{differs[0]}: the subject differs from the sha256 declared for it"
        )
    code = repocode.subject_code(root, bench, parts.files)
    state = protocol.subject_state(root, subject, code)
    gitrepo.require_committed(root, [*sorted(parts.files), methodlog.LOG_PATH])
    _check_scorable(root, bench, analysis, loaded.truths, log, bool(previous))
    imports = _import_code(root, bench, analysis, parts, code)
    if subject.version_cmd and not install.version_uses(subject):
        # Only now: the command is committed and the artefact is the declared one.
        rules = commands.rules(bench, subject)
        prefix, _ = measure.isolation(bench.require_network_isolation)
        version = protocol.command_version(root, subject, rules, bench.env_pass, prefix)
        state = dataclasses.replace(state, version=version)
    left = repocode.left_out(root, bench, parts.files)
    return parts, protocol.as_record(state), imports, left


def _subject_successor(
    root: Path, name: str, analysis: str, asked: int | None
) -> tuple[int, dict]:
    """The next number and the protocol of the lock it follows."""
    latest = _latest(root, analysis)
    if not latest:
        raise LockError(f"no lock for {analysis}: --subject follows an existing one")
    if asked not in (None, latest + 1):
        raise LockError(
            f"cannot add {name}: the next number is {analysis}.{latest + 1}"
        )
    return latest + 1, _read(root / _rel(analysis, latest))["protocol"]


def add(root: Path, name: str, subject_only: bool = False) -> Path:
    """Write a new lock; an existing one is never overwritten.

    With subject_only, a successor that keeps the protocol and needs no new
    method-log entry, for a change to the tool under test alone.
    """
    root = root.resolve()
    analysis, asked = _split(name)
    with _lock_errors():
        declared = _declared(root, analysis)
        previous = None
        if subject_only:
            sequence, previous = _subject_successor(root, name, analysis, asked)
            entries = methodlog.entry_numbers(methodlog.read_log(root), analysis)
        else:
            sequence = _next_sequence(root, name, analysis, asked)
            entries = _log_entries(root, analysis, sequence)
        parts, subject, imports, left = _build(root, declared, previous)
        bench = declare.load(root).bench
        listed = bench.not_subject_code
        # a subject lock keeps the list it was given: a path may be gone by now
        if not subject_only and (none := repocode.unmatched(root, bench)):
            raise LockError(
                f"not_subject_code: {none[0]} matches no tracked code file, so it "
                "would leave nothing out"
            )
    record = {
        "format": 1,
        "analysis": analysis,
        "sequence": sequence,
        "created": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "log_entries": list(entries),
        "protocol": protocol.as_record(parts),
        "subject": subject,
        "scoring_imports": imports,
    }
    if listed:  # outside both hashes: the names say what no hash holds
        held = sincelock.locked_digests(root, bench, record)  # artefacts too
        left = [n for n in left if os.path.normpath(root / n) not in held]
        record["not_subject_code"] = {"paths": list(listed), "files": left}
    path = root / _rel(analysis, sequence)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return path


def verify(
    root: Path,
    name: str,
    rehash: bool = False,
    run_version_cmd: bool = False,
    locked_entries_only: bool = False,
    prefix: tuple[str, ...] | None = None,
) -> Verification:
    """Recompute both hashes and name what differs from the lock.

    version_cmd is not run unless asked for: the checkout names the command.
    `prefix` is a caller's probe of network isolation, so that there is one.
    """
    root = root.resolve()
    analysis, sequence = _existing(root, name)
    record = _read(root / _rel(analysis, sequence))
    with _lock_errors():
        loaded = declare.load(root)
        bench = loaded.bench
        found = [a for a in bench.analyses if a.id == analysis]
        declared = found[0] if found else Analysis(analysis, "", (), ())
        log = lockcompare.log_text(root, record, locked_entries_only)
        now = protocol.as_record(
            protocol.collect(root, bench, declared, log, loaded.truths)
        )
        changes = lockcompare.protocol_changes(record["protocol"], now, analysis)
        if not found:
            changes.append(f"analysis {analysis} is no longer declared")
        if rehash:
            changes += lockcompare.data_changes(root, bench)
        subject, version = lockcompare.subject_changes(
            root, bench, record, now, run_version_cmd, prefix
        )
        lock_name = Path(_rel(analysis, sequence)).stem
    return Verification(
        lock_name, tuple(changes), tuple(subject), version, pushed(root, lock_name)
    )


def current(root: Path, name: str) -> tuple[str, dict, str]:
    """The latest lock of an analysis: its name, contents and adding commit."""
    root = root.resolve()
    analysis, sequence = _existing(root, name)
    rel = _rel(analysis, sequence)
    with _lock_errors():
        commit = gitrepo.adding_commit(root, rel)
    return Path(rel).stem, _read(root / rel), commit or ""


def pushed(root: Path, name: str) -> bool:
    """Whether the commit that added the lock is on a tracking branch of the
    remote that bench.toml declares."""
    root = root.resolve()
    _split(name)  # a bad name is an error, a missing lock is just not pushed
    try:
        analysis, sequence = _existing(root, name)
    except LockError:
        return False
    rel = _rel(analysis, sequence)
    with _lock_errors():
        commit = gitrepo.adding_commit(root, rel)
        if commit is None:
            return False
        if gitrepo.content_at(root, commit, rel) != (root / rel).read_bytes():
            return False
        remote = declare.load(root).bench.remote
        return bool(remote) and gitrepo.on_remote(root, commit, remote)
