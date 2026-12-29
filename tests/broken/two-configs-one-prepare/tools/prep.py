"""Installs the model."""

import pathlib
import shutil
import sys

shutil.copy(sys.argv[1], pathlib.Path(sys.argv[2]) / "model.txt")
