"""Installs the model, and notes the threads it was built for."""

import pathlib
import shutil
import sys

install = pathlib.Path(sys.argv[2])
shutil.copy(sys.argv[1], install / "model.txt")
(install / "threads.txt").write_text(sys.argv[3], encoding="utf-8")
