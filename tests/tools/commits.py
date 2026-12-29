"""Calls correctly, then commits to the repository."""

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
import subprocess

if os.environ.get("HK_REPO"):
    command = ["git", "-C", os.environ["HK_REPO"], "commit", "-q", "--allow-empty"]
    subprocess.run([*command, "-m", "made while running"], check=True)
