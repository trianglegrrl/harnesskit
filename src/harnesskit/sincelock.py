"""Tracked files that changed after the lock and that its hashes do not hold.

A parser or wrapper may read a file no declaration names, and a declared file
may differ from what was locked. Either is named: in run.json and the export.
A file is covered only when its content is what the lock holds for it.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path

from harnesskit import declare, gitrepo, hashing, methodlog, protocol
from harnesskit.cleantree import LOCK_DIR
from harnesskit.declare_model import Artefact, Bench


def _artefacts(bench: Bench, record: dict) -> Iterator[tuple[Artefact, str]]:
    """Each declared artefact and resource with the digest the lock holds."""
    locked, subject = record["protocol"], bench.subject
    owners = (
        ("tool", "competitor_artefacts", "", bench.tools),
        ("tree", "tree_artefacts", "", bench.trees),
        ("converter", "competitor_artefacts", "converter ", bench.converters),
    )
    for label, part, prefix, items in owners:
        for owner in items:
            if owner.artefact:
                if owner is subject:
                    digest = record["subject"]["artefact_sha256"]
                else:
                    digest = locked[part].get(f"{prefix}{owner.id}", "")
                yield owner.artefact, digest
            for r in owner.resources:
                key = f"{label} {owner.id}: {r.id}"
                yield r.artefact, locked["resource_artefacts"].get(key, "")


def _is(path: Path, digest: str) -> bool:
    return path.is_file() and hashing.sha256_file(path) == digest


def _by_manifest(manifest: Path, folder: Path, digest: str) -> Iterator[tuple]:
    """A manifest's entries count only while it is the one that was locked."""
    if _is(manifest, digest):
        for entry in hashing.read_manifest(manifest):
            yield folder / entry.path, entry.sha256


def _locked_digests(root: Path, bench: Bench, record: dict) -> dict[str, set[str]]:
    """Path to the sha256 the lock holds for it, directly or by a manifest."""
    files = record["protocol"]["files"]
    pairs = [(root / rel, digest) for rel, digest in files.items()]
    pairs += [(root / r, d) for r, d in record["subject"]["repository_code"].items()]
    for item, digest in _artefacts(bench, record):
        if item.manifest:
            manifest = root / item.manifest
            pairs += _by_manifest(manifest, root / item.path, digest)
            pairs.append((manifest, digest))
        else:
            pairs.append((root / item.path, digest))
    for rel in [d.manifest for d in bench.datasets] + [
        i.manifest for i in bench.inputs if not i.from_input
    ]:
        manifest = root / rel
        held = files.get(os.path.normpath(rel), "")
        pairs += _by_manifest(manifest, manifest.parent, held)
    found: dict[str, set[str]] = {}
    for path, digest in pairs:
        found.setdefault(os.path.normpath(path), set()).add(digest)
    return found


def _new_lock(root: Path, bench: Bench, status: str, path: str) -> bool:
    """A lock of a declared analysis, added since this one."""
    names = "|".join(re.escape(a.id) for a in bench.analyses)
    return (
        status == "A"
        and Path(path).parent == root / LOCK_DIR
        and re.fullmatch(rf"(?:{names})(?:\.[1-9]\d*)?\.json", Path(path).name)
        is not None
    )


def names(root: Path, record: dict, commit: str, bench: Bench) -> list[str]:
    """Those that differ between the lock's commit and the working tree,
    committed or not; git's names, relative to the project."""
    root = root.resolve()
    top = gitrepo.top(root)
    if top is None:
        raise gitrepo.GitError(f"{root}: not a git repository")
    digests = _locked_digests(root, bench, record)
    # bench.toml is hashed as data, without the subject's own keys
    bench_file = str(root / declare.BENCH_PATH)
    data = {declare.BENCH_PATH: digests.pop(bench_file, {""}).pop()}
    if not protocol.moved(root, data, record["subject"]["id"]):
        digests[bench_file] = {hashing.sha256_file(root / declare.BENCH_PATH)}
    found = []
    for status, name in gitrepo.differing(top.resolve(), commit):
        path = os.path.normpath(top.resolve() / name)
        if path == str(root / methodlog.LOG_PATH):
            continue
        if _new_lock(root, bench, status, path):
            continue
        if Path(path).is_file() and hashing.sha256_file(Path(path)) in digests.get(
            path, ()
        ):
            continue
        found.append(Path(os.path.relpath(path, root)).as_posix())
    return sorted(found)
