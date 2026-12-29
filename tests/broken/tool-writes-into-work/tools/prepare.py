"""Puts an index in the work directory, as a prepare should."""

import pathlib
import sys

pathlib.Path(sys.argv[1], "index").write_text("built\n", encoding="utf-8")
