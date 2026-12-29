"""Writes the index a run reads: every call, or the quick mode's one call."""

import pathlib
import sys

model, out, mode = sys.argv[1:]
rows = [line.split("\t") for line in pathlib.Path(model).read_text(encoding="utf-8").splitlines()]
text = "".join(f"{s}\t{c if mode == 'full' else rows[0][1]}\n" for s, c in rows)
pathlib.Path(out).write_text(text, encoding="utf-8")
