"""As the ok project's, but it reads a table no declaration names."""

from pathlib import Path


def tree(path: Path):
    parent = dict(line.split("\t") for line in path.read_text(encoding="utf-8").splitlines())
    table = (Path(__file__).parent / "harness/synonyms.tsv").read_text(encoding="utf-8")
    names = dict(line.split("\t") for line in table.splitlines())
    nodes = set(parent) | set(parent.values())

    def node_of(name):
        name = names.get(name, name)
        return name if name in nodes else None

    return parent, node_of
