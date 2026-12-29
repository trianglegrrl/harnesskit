"""Compare a lock with what is declared and on disk now."""

from __future__ import annotations

import dataclasses
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from harnesskit import artefacts, commands, declare, hashing, install, methodlog
from harnesskit import measure, pipeline, protocol, repocode, templates
from harnesskit.declare_model import Tool

ARTEFACT_PARTS = (
    ("competitor_artefacts", "competitor artefact"),
    ("tree_artefacts", "tree artefact"),
    ("resource_artefacts", "resource"),
)


class LockError(Exception):
    """A lock cannot be written or read."""


def _differing(old: dict, new: dict) -> list[str]:
    return sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))


def protocol_changes(stored: dict, now: dict, analysis: str) -> list[str]:
    changes = _differing(stored["files"], now["files"])
    for key, label in ARTEFACT_PARTS:
        changes += [f"{label} {k}" for k in _differing(stored[key], now[key])]
    if stored["method_log"] != now["method_log"]:
        changes.append(f"{methodlog.LOG_PATH} entries for {analysis}")
    if not changes and stored["hash"] != now["hash"]:
        changes.append("the lock's hash does not match its own contents")
    return changes


def data_changes(root: Path, bench: declare.Bench) -> Iterator[str]:
    """Recompute every declared artefact and resource that is there, and the
    files listed by each manifest."""
    # a converted input's manifest lists what the converter makes, which is
    # checked when a run makes it and is not in the tree
    for rel in [d.manifest for d in bench.datasets] + [
        i.manifest for i in bench.inputs if not i.from_input
    ]:
        if (root / rel).is_file():
            for problem in hashing.verify_manifest(root / rel):
                yield f"{rel}: {problem}"
    for owner in (*bench.tools, *bench.trees, *bench.converters):
        for item in (owner.artefact, *(r.artefact for r in owner.resources)):
            # a single file that is not there has nothing to compare: a run
            # that needs it is refused, and a tracked one is listed as changed
            if item and (root / (item.manifest or item.path)).is_file():
                yield from artefacts.problems(root, item)


def _checked_version(
    root: Path,
    subject: Tool,
    state: protocol.SubjectState,
    record: dict,
    now: dict,
    prefix: tuple[str, ...] | None,
) -> str:
    """Run version_cmd only if it, the artefact and the whole protocol are
    what the lock holds."""
    stored = record["subject"]
    refused = "version_cmd not run: "
    if list(state.version_cmd) != stored["version_cmd"]:
        raise LockError(f"{refused}it differs from the one in the lock.")
    if state.artefact_sha256 != stored["artefact_sha256"]:
        raise LockError(f"{refused}the artefact differs from the one in the lock.")
    if differs := _code_changes(stored, state):
        raise LockError(f"{refused}the subject's code differs: {', '.join(differs)}")
    loaded = declare.load(root)
    if loaded.problems:
        raise LockError(f"{refused}the declaration has problems: {loaded.problems[0]}")
    if now["hash"] != record["protocol"]["hash"]:
        changes = protocol_changes(record["protocol"], now, record["analysis"])
        raise LockError(
            f"{refused}the protocol differs from the lock: {', '.join(changes)}"
        )
    for resource in subject.resources:
        if artefacts.problems(root, resource.artefact):
            raise LockError(f"{refused}{resource.artefact.path} is not as declared.")
    _paths_are_locked(root, subject, record["protocol"]["files"])
    rules = commands.rules(loaded.bench, subject)
    if prefix is None:
        prefix, _ = measure.isolation(loaded.bench.require_network_isolation)
    return protocol.command_version(root, subject, rules, loaded.bench.env_pass, prefix)


def _paths_are_locked(root: Path, subject: Tool, locked: dict) -> None:
    """Every file version_cmd names must be in the verified artefact or a
    verified resource, or be a protocol file of the lock, unchanged."""
    owned = [subject.artefact, *(r.artefact for r in subject.resources)]
    verified = [Path(a.path).as_posix() for a in owned]
    values = commands.declared_values(root, subject)
    try:
        named = pipeline.paths(root, subject.version_cmd, values)
    except pipeline.UnresolvedError as error:
        raise LockError(f"version_cmd not run: {error}") from None
    for path in named:
        if templates.within(path, verified):
            continue
        full = root / path
        if not full.is_file() or locked.get(path) != hashing.sha256_file(full):
            raise LockError(f"version_cmd not run: {path} is not in the lock.")


def _code_changes(stored: dict, state: protocol.SubjectState) -> list[str]:
    """The files of the subject's code that are not as the lock has them."""
    return _differing(stored.get("repository_code", {}), dict(state.repository_code))


def subject_changes(
    root: Path,
    bench: declare.Bench,
    record: dict,
    now: dict,
    run_version_cmd: bool,
    prefix: tuple[str, ...] | None,
) -> tuple[list[str], str]:
    """What differs in the subject, and how far its version was checked."""
    stored, subject = record["subject"], bench.subject
    fields = {key: value for key, value in stored.items() if key != "hash"}
    tampered = hashing.hash_data(fields) != stored["hash"]
    notes = ["the lock's hash does not match its own contents"] if tampered else []
    if subject is None or subject.artefact is None:
        return [
            "no single subject tool with an artefact is declared",
            *notes,
        ], "declared"
    code = repocode.subject_code(root, bench, now["files"])
    state = protocol.subject_state(root, subject, code)
    status = "declared"
    if install.version_uses(subject):
        state = dataclasses.replace(state, version=stored["version"])  # run records it
    elif state.version_cmd or stored["version_cmd"]:
        status = "not checked"
        if run_version_cmd:
            version = _checked_version(root, subject, state, record, now, prefix)
            state = dataclasses.replace(state, version=version)
            status = "checked"
    current = protocol.as_record(state)
    skipped = {"hash"} | ({"version"} if status == "not checked" else set())
    changed = [k for k in _differing(stored, current) if k not in skipped]
    if "repository_code" in changed:  # name the files, not the field
        at = changed.index("repository_code")
        changed[at : at + 1] = _code_changes(stored, state)
    return [*changed, *notes], status


def log_text(root: Path, record: dict, locked_entries_only: bool) -> str:
    """The method log, or only the entries the lock was made with.

    Scoring and export take the locked entries. `hk lock verify` and a run's
    checks take the whole log, so that they report an entry added since the
    lock.
    """
    if not (root / methodlog.LOG_PATH).is_file():
        return ""
    log = methodlog.read_log(root)
    try:
        entries = methodlog.parse(log)
    except methodlog.MethodLogError as error:
        raise LockError(str(error)) from None
    # a lock names its entries by number, so no two may share one
    if twice := [n for n, c in Counter(e.number for e in entries).items() if c > 1]:
        raise LockError(f"{methodlog.LOG_PATH} has two entries numbered {twice[0]}")
    if not locked_entries_only:
        return log
    return "\n".join(e.text for e in entries if e.number in record["log_entries"])
