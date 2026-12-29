"""Finds its model only from its own directory, and drops a file there."""

import pathlib
import sys

source, out = sys.argv[2], sys.argv[3]
text = pathlib.Path("model.txt").read_text(encoding="utf-8")
calls = dict(line.split("\t") for line in text.splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
pathlib.Path(out).write_text("".join(f"{s}\t{calls[s]}\n" for s in samples), "utf-8")
pathlib.Path("dropped.txt").write_text(text, encoding="utf-8")
