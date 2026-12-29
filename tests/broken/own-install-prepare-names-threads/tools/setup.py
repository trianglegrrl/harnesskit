"""Builds an index that records the number it was built with, if given one."""

import pathlib
import sys

model, install, *number = sys.argv[1:]
rows = pathlib.Path(model).read_text(encoding="utf-8").splitlines()
text = "".join(f"{row}{''.join('-' + n for n in number)}\n" for row in rows)
pathlib.Path(install, "index.tsv").write_text(text, encoding="utf-8")
