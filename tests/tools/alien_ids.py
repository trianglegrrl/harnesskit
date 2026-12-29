"""Also emits a sample that was never declared, everywhere it can."""

import os
import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3:]
if os.environ.get("HK_MARKER"):
    pathlib.Path(os.environ["HK_MARKER"]).touch()
calls = dict(l.split("\t") for l in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
rows = [f"{name}\t{calls[name]}" for name in samples]
pathlib.Path(out[0]).write_text("\n".join(rows) + "\n", encoding="utf-8")
import sys as _sys

alien = "ALIEN" + "-9001"
with open(out[0], "a", encoding="utf-8") as handle:
    handle.write(f"{alien}\tCALL-X\n{alien}\tCALL-X\n")
print(alien)
print(alien, file=_sys.stderr)
