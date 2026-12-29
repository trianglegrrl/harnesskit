"""Two children each hold 80 MB at the same time."""

import os
import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3:]
if os.environ.get("HK_MARKER"):
    pathlib.Path(os.environ["HK_MARKER"]).touch()
calls = dict(l.split("\t") for l in pathlib.Path(model).read_text(encoding="utf-8").splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
rows = [f"{name}\t{calls[name]}" for name in samples]
import subprocess

hold = "import sys,time; block = b'x' * (80 * 1024 * 1024); time.sleep(1.5)"
running = [subprocess.Popen([sys.executable, "-c", hold]) for _ in range(2)]
for child in running:
    child.wait()
pathlib.Path(out[0]).write_text("\n".join(rows) + "\n", encoding="utf-8")
