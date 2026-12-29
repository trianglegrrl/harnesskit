"""Stands for a package install: takes what the machine offers now."""

import os
import pathlib
import shutil
import sys

model, install = sys.argv[1], pathlib.Path(sys.argv[2])
shutil.copy(model, install / "model.txt")
shutil.copy(os.environ["HK_REPO"], install / "dependency.txt")
