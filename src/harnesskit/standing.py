"""Whether results still belong to what is locked and declared."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from harnesskit import lock
from harnesskit.results import Results


class StandingError(Exception):
    """The results, the lock and the files do not belong together."""


@dataclass(frozen=True)
class Standing:
    name: str
    record: dict
    commit: str


def check(root: Path, analysis: str, results: Results) -> Standing:
    """The protocol and the subject must be the locked ones, and every run made
    under them: checked before any code of the project is imported.

    Method-log entries added since the lock do not change the protocol of
    results already made; the locked entries themselves must be unchanged.
    """
    name, record, commit = lock.current(root, analysis)
    found = lock.verify(root, name, locked_entries_only=True)
    if found.protocol_changes:
        raise StandingError(
            f"the protocol differs from lock {name}: "
            f"{', '.join(found.protocol_changes)}"
        )
    if found.subject_changes:
        raise StandingError(
            f"stale: the subject differs from lock {name}: "
            f"{', '.join(found.subject_changes)}"
        )
    for run in results.runs:
        if run.record.get("subject_hash") != record["subject"]["hash"]:
            raise StandingError(
                f"stale: {run.name} was made with an earlier subject than lock {name}"
            )
    hashes = {run.record.get("protocol_hash") for run in results.runs}
    if len(hashes) > 1:
        raise StandingError("the results mix protocol hashes")
    if hashes != {record["protocol"]["hash"]}:
        raise StandingError(f"the results are stale: not run under lock {name}")
    return Standing(name, record, commit)
