"""Print the artefact as its version, and leave a marker to show it ran."""

import os
import pathlib
import sys

pathlib.Path("marker").touch()
text = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8").strip()
print(text + os.environ.get("HK_TEST_VERSION_SUFFIX", ""))
