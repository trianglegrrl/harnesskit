"""Writes its environment to HK_LOG, then calls as the model says."""

import json
import os
import pathlib
import sys

model, source, out = sys.argv[1:4]
with open(os.environ["HK_LOG"], "w", encoding="utf-8") as handle:
    json.dump(dict(os.environ), handle)
calls = dict(l.split("\t") for l in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
rows = [f"{name}\t{calls[name]}" for name in samples]
pathlib.Path(out).write_text("\n".join(rows) + "\n", encoding="utf-8")
