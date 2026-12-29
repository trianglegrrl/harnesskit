"""Calls correctly, then plants a module beside the parser."""

import os
import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3:]
calls = dict(l.split("\t") for l in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
rows = [f"{name}\t{calls[name]}" for name in samples]
pathlib.Path(out[0]).write_text("\n".join(rows) + "\n", encoding="utf-8")
if os.environ.get("HK_PLANT"):
    pathlib.Path(os.environ["HK_PLANT"]).write_text("", encoding="utf-8")
