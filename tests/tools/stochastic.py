"""Changes the call of S1 on every second run."""

import os
import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3:]
if os.environ.get("HK_MARKER"):
    pathlib.Path(os.environ["HK_MARKER"]).touch()
calls = dict(l.split("\t") for l in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
rows = [f"{name}\t{calls[name]}" for name in samples]
# state outside the run: its working directory is new each time
counter = pathlib.Path(os.environ["HK_MARKER"]).with_name("count")
runs = int(counter.read_text(encoding="utf-8")) if counter.exists() else 0
counter.write_text(str(runs + 1), encoding="utf-8")
if runs % 2:
    rows[0] += "-other"
pathlib.Path(out[0]).write_text("\n".join(rows) + "\n", encoding="utf-8")
