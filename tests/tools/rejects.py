"""Refuses its input outright, with the exit code the declaration names."""

import sys

print("unsupported input format", file=sys.stderr)
sys.exit(65)
