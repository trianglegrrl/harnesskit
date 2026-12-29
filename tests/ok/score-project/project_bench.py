"""Parser of the score fixture: "sample<TAB>call" lines; an empty call is none."""

from pathlib import Path


def parse(path: Path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        sample, call = line.split("\t")
        rows.append((sample, "call" if call else "no-call", call or None))
    return rows
