"""Writes the index into every place it is given."""

import pathlib
import sys

model, *places = sys.argv[1:]
for place in places:
    text = pathlib.Path(model).read_text(encoding="utf-8")
    pathlib.Path(place, "index.tsv").write_text(text, encoding="utf-8")
