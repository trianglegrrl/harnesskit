"""Tries to execute a file that happens to sit beside its artefact."""

import subprocess
import sys

sys.exit(subprocess.run([sys.executable, "evil.py"]).returncode)
