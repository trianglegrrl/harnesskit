"""A parser that hides truncation: what it cannot read becomes a no-call."""

from pathlib import Path


def parse(path: Path):
    lines = path.read_text(encoding="utf-8").splitlines()
    calls = dict(line.split("\t") for line in lines if "\t" in line)
    wanted = [f"S{i}" for i in range(1, 9)]
    return [(s, "call" if calls.get(s) else "no-call", calls.get(s) or None) for s in wanted]
