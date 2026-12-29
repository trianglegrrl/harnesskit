"""The parser of the run fixture: "sample<TAB>call" lines; an empty call is none."""

from pathlib import Path

import helper  # noqa: F401


def parse(path: Path):
    files = sorted(path.iterdir()) if path.is_dir() else [path]
    rows = []
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines():
            sample, call = line.split("\t")
            rows.append((sample, "call" if call else "no-call", call or None))
    return rows
