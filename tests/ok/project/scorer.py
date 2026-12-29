"""The tree mapping of the fixture project."""


def reftree(tree):
    parent = {"a": "root", "b": "a"}
    return parent, lambda name: name if name in {*parent, "root"} else None
