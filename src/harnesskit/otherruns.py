"""The other scored results of the same lock, so that a repeat is seen.

The results directory is the one that holds the exported results: its
subdirectories are searched. Nothing is signed, so a deleted or moved run is
not found.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path


def _records(results: Path) -> Iterator[dict]:
    """Every readable run record; what is not one says nothing of a run."""
    for path in results.glob("runs/*/record.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict):
            yield record


def beside(results: Path, protocol_hash: str, subject_hash: str) -> list[dict]:
    """Name and start of each other scored result set under these hashes,
    finished or not."""
    results = results.resolve()
    found = []
    for other in sorted(results.parent.iterdir()):
        if other.resolve() == results or not (other / "runs").is_dir():
            continue
        starts = [
            str(r.get("started", ""))
            for r in _records(other)
            if r.get("pilot") is False
            and r.get("protocol_hash") == protocol_hash
            and r.get("subject_hash") == subject_hash
        ]
        if starts:
            found.append({"results": other.name, "started": min(starts)})
    return found
