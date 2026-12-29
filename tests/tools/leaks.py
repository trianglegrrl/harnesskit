"""Also writes its calls to stderr, stdout and its directory."""

import os
import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3:]
if os.environ.get("HK_MARKER"):
    pathlib.Path(os.environ["HK_MARKER"]).touch()
calls = dict(l.split("\t") for l in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
rows = [f"{name}\t{calls[name]}" for name in samples]
print("\n".join(rows))
print("\n".join(rows), file=sys.stderr)
pathlib.Path("leak.txt").write_text(str(rows), encoding="utf-8")
pathlib.Path(out[0]).write_text("\n".join(rows) + "\n", encoding="utf-8")
