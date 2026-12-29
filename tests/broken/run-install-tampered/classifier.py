import os
import pathlib

pathlib.Path(os.environ["HK_MARKER"]).touch()
