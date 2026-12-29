"""What the two hashes of a lock are made of (SPEC section 2)."""

from __future__ import annotations

import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from harnesskit import artefacts, commands, declare, hashing, install, methodlog
from harnesskit import environment, mirror, pipeline, repocode
from harnesskit.launch import home
from harnesskit.declare_model import Analysis, Bench, Tool, Truth

MISSING = artefacts.MISSING
_VERSION_TIMEOUT_S = 60
# What a fix to the tool under test may change without a new protocol.
_SUBJECT_KEYS = ("artefact", "version", "version_cmd")
# Whether a licence's condition is cleared may change under a lock: export reads
# it from the tree as it is then. The terms themselves stay hashed.
_WITH_TERMS = ("tool", "tree", "converter")
_TERMS_STATE = "terms_state"


class ProtocolError(Exception):
    """A part of the protocol or subject cannot be computed."""


@dataclass(frozen=True)
class Protocol:
    files: Mapping[str, str]
    method_log: str
    competitor_artefacts: Mapping[str, str]
    tree_artefacts: Mapping[str, str]
    resource_artefacts: Mapping[str, str]


@dataclass(frozen=True)
class SubjectState:
    id: str
    version: str
    version_cmd: tuple[str, ...]
    artefact_sha256: str
    # the tracked code the protocol does not hold, path to sha256
    repository_code: Mapping[str, str]


def as_record(part: Protocol | SubjectState) -> dict:
    """The stored form: the fields and one hash over them."""
    fields = {}
    for name, value in vars(part).items():
        if isinstance(value, Mapping):
            value = dict(value)
        fields[name] = list(value) if isinstance(value, tuple) else value
    return {"hash": hashing.hash_data(fields), **fields}


def _inside(root: Path, rel: str) -> str:
    """The path relative to the root, with links followed."""
    full = (root / rel).resolve()
    if not full.is_relative_to(root):
        raise ProtocolError(f"{rel}: protocol files must be inside the project")
    return full.relative_to(root).as_posix()


def _without(table: object, keys: tuple[str, ...]) -> object:
    if not isinstance(table, dict):
        return table
    return {k: v for k, v in table.items() if k not in keys}


def _bench_hash(root: Path, subject: Tool | None) -> str:
    """bench.toml as data, without what a fix to the subject changes and without
    any terms_state."""
    kept = dict(declare.read_toml(root / declare.BENCH_PATH))
    for kind in _WITH_TERMS:
        if isinstance(kept.get(kind), list):
            kept[kind] = [_without(table, (_TERMS_STATE,)) for table in kept[kind]]
    if subject and isinstance(kept.get("tool"), list):
        kept["tool"] = [
            _without(tool, _SUBJECT_KEYS)
            if isinstance(tool, dict) and tool.get("id") == subject.id
            else tool
            for tool in kept["tool"]
        ]
    return hashing.hash_data(kept)


def _file_hash(root: Path, rel: str) -> str:
    full = root / rel
    return hashing.sha256_file(full) if full.is_file() else MISSING


def _parsers(root: Path, bench: Bench) -> dict[str, str]:
    """The source files of the parsers and of the tree mappings."""
    named = [("parser", t.parser) for t in bench.tools if t.status == "run"]
    named += [("mapping", tree.mapping) for tree in bench.trees]
    found = {}
    for kind, function in named:
        if not function:
            continue
        source = declare.parser_source(root, function)
        if source is None:
            found[f"{kind} {function}"] = MISSING
        else:
            rel = _inside(root, source.relative_to(root).as_posix())
            found[rel] = _file_hash(root, rel)
    return found


def _declared_files(
    bench: Bench, analysis: Analysis, truths: tuple[Truth, ...]
) -> list[str]:
    """Every file the declarations name that shapes a result. The subject's own
    artefact manifest is left out: it changes with the subject."""
    subject = bench.subject
    owners = (*bench.tools, *bench.trees, *bench.converters)
    named = [
        declare.TRUTH_PATH,
        *analysis.protocol_files,
        *(p for d in bench.datasets for p in (d.manifest, d.samples, d.pairs)),
        *(p for i in bench.inputs for p in (i.manifest, i.sample_files)),
        *(tree.differences for tree in bench.trees),
        *(tool.wrapper for tool in bench.tools if tool.status == "run"),
        *(o.artefact.manifest for o in owners if o.artefact and o is not subject),
        *(r.artefact.manifest for o in owners for r in o.resources),
        *(truth.pairs for truth in truths),
        *(truth.labels for truth in truths),
    ]
    return [name for name in named if name]


def _artefact_hashes(root: Path, bench: Bench) -> dict[str, dict[str, str]]:
    """What the declarations say of every artefact that is not the subject's."""
    subject_id = bench.subject.id if bench.subject else None
    labelled = [("tool", t) for t in bench.tools]
    labelled += [("tree", t) for t in bench.trees]
    labelled += [("converter", c) for c in bench.converters]
    competitors = {
        tool.id: artefacts.declared(root, tool.artefact)
        for tool in bench.tools
        if tool.artefact and tool.id != subject_id
    }
    competitors |= {
        f"converter {c.id}": artefacts.declared(root, c.artefact)
        for c in bench.converters
        if c.artefact
    }
    return {
        "competitor_artefacts": competitors,
        "tree_artefacts": {
            tree.id: artefacts.declared(root, tree.artefact)
            for tree in bench.trees
            if tree.artefact
        },
        "resource_artefacts": {
            f"{label} {owner.id}: {r.id}": artefacts.declared(root, r.artefact)
            for label, owner in labelled
            for r in owner.resources
        },
    }


def collect(
    root: Path,
    bench: Bench,
    analysis: Analysis,
    log: str,
    truths: tuple[Truth, ...] = (),
) -> Protocol:
    """The protocol of one analysis; root must be resolved."""
    names = _declared_files(bench, analysis, truths)
    inside = [_inside(root, name) for name in names]
    files = {rel: _file_hash(root, rel) for rel in inside}
    files |= _parsers(root, bench)
    files |= repocode.protocol_code(root, bench)
    files[declare.BENCH_PATH] = _bench_hash(root, bench.subject)
    hashes = _artefact_hashes(root, bench)
    return Protocol(
        files=MappingProxyType(files),
        # `log` is the current log at `lock add`, and only the locked entries
        # when a lock is checked (lockcompare.log_text).
        method_log=hashing.hash_data(methodlog.entries_text(log, analysis.id)),
        **{key: MappingProxyType(value) for key, value in hashes.items()},
    )


def command_version(
    root: Path,
    subject: Tool,
    rules: pipeline.Rules,
    env_pass: tuple[str, ...],
    prefix: tuple[str, ...],
) -> str:
    """Run the subject's version_cmd. It runs code the checkout names: the
    caller must first have shown that it and the artefact are the expected ones."""
    values = {"artefact": root / subject.artefact.path}
    values["artefact_dir"] = pipeline.artefact_dir(root, subject.artefact)
    for resource in subject.resources:
        values[f"resource:{resource.id}"] = root / resource.artefact.path
    try:
        built = pipeline.build(
            root, subject.version_cmd, values, rules, commands.launcher
        )
    except commands.LauncherError as error:
        raise ProtocolError(f"subject version_cmd: {error}") from None
    if built.problems:
        raise ProtocolError(f"subject version_cmd not run: {built.problems[0]}")
    items = [subject.artefact, *(r.artefact for r in subject.resources)]
    files = mirror.verified(root, items, rules.hashed)
    with mirror.started_in(home(root, subject), files) as cwd:
        env = environment.build((*env_pass, *subject.env_pass))
        return run_version(root, list(built.argv), env, cwd, prefix)


def run_version(
    root: Path,
    args: list[str],
    env: dict[str, str],
    cwd: Path | None = None,
    prefix: tuple[str, ...] = (),
) -> str:
    """The output of an argv that has been built and checked; no shell."""
    try:
        done = subprocess.run(
            [*prefix, *args],
            shell=False,
            cwd=cwd or root,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_VERSION_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ProtocolError(f"subject version_cmd failed: {error}") from None
    if done.returncode:
        raise ProtocolError(f"subject version_cmd exited {done.returncode}")
    output = done.stdout.strip() or done.stderr.strip()
    if not output:
        raise ProtocolError("subject version_cmd printed nothing")
    return output


def moved(root: Path, files: Mapping[str, str], subject_id: str) -> list[str]:
    """The protocol files of a lock that are no longer what it holds."""
    found = []
    for rel, digest in files.items():
        if rel == declare.BENCH_PATH:
            bench = declare.load(root).bench
            subject = next((t for t in bench.tools if t.id == subject_id), None)
            now = _bench_hash(root, subject)
        else:
            now = _file_hash(root, rel)
        if now != digest:
            found.append(rel)
    return found


def subject_state(root: Path, subject: Tool, code: Mapping[str, str]) -> SubjectState:
    """The subject as it is on disk now. Runs nothing: with a version_cmd the
    version is left empty for command_version to fill."""
    if subject.artefact is None:
        raise ProtocolError("the subject tool has no artefact")
    found = artefacts.digest(root, subject.artefact)
    ran = subject.version_cmd and not install.version_uses(subject)
    version = "" if ran else subject.version
    held = MappingProxyType(dict(code))
    return SubjectState(subject.id, version, subject.version_cmd, found, held)
