"""Calls one sample, and after the first does what HK_MODE says."""

import os
import pathlib
import sys

model, source, out = sys.argv[1], sys.argv[2], sys.argv[3]
text = pathlib.Path(model).read_text(encoding="utf-8")
calls = dict(line.split("\t") for line in text.splitlines())
samples = pathlib.Path(source).read_text(encoding="utf-8").split()
pathlib.Path(out).write_text("".join(f"{s}\t{calls[s]}\n" for s in samples), "utf-8")
with open(os.environ["HK_LOG"], "a", encoding="utf-8") as handle:
    handle.write(samples[0] + "\n")
mode = os.environ.get("HK_MODE") if samples == ["S1"] else None
if mode == "longer":
    pathlib.Path(model).write_text(text + "S9\tZ\n", encoding="utf-8")
if mode == "same":  # same size, same inode, the old mtime put back
    before = os.stat(model)
    with open(model, "r+b") as handle:
        handle.write(text.replace("CALL-C", "CALL-X").encode("utf-8"))
    os.utime(model, ns=(before.st_atime_ns, before.st_mtime_ns))
if mode == "plant":
    pathlib.Path(os.environ["HK_PLANT"]).write_text("", encoding="utf-8")
if mode == "parser":  # the parser, same size, the old mtime put back
    target = os.environ["HK_PLANT"]
    before = os.stat(target)
    with open(target, "r+b") as handle:
        data = handle.read().replace(b"run fixture", b"RUN FIXTURE")
        handle.seek(0)
        handle.write(data)
    os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
