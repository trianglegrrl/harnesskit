"""Sleeps past its time limit; its child would outlive it."""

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
import time

later = "import time,pathlib,os; time.sleep(3); pathlib.Path(os.environ['HK_LATE']).touch()"
if os.environ.get("HK_LATE"):
    subprocess.Popen([sys.executable, "-c", later])
time.sleep(60)
