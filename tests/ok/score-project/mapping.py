"""Child, tab, parent lines; a call is placed when its name is a node."""

from pathlib import Path


def tree(path: Path):
    parent = dict(line.split("\t") for line in path.read_text(encoding="utf-8").splitlines())
    nodes = set(parent) | set(parent.values())
    return parent, lambda name: name if name in nodes else None
