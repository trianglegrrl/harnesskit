"""Declarations still being written: problems and placeholders at once, read by
`hk` as a program."""

import os
import shutil
import subprocess
import sys

from conftest import TESTS

UNLISTED = "that is not a hashed file, under {install}, or a declared launcher"
PROBLEMS = [
    "truth thinned: unknown key 'configs'",
    "truth thinned: 'config_pairs' is required",
    "analysis speed-accuracy: protocol file rules/gone.py does not exist",
    f"tool alphacall: version_cmd has a first token 'alphacall' {UNLISTED}",
    f"tool alphacall: run of alphacall-vcf has a first token 'alphacall' {UNLISTED}",
]
PLACEHOLDERS = [
    'tool betacall: version_cmd[0] = "TODO: how it prints its version"',
    'tool betacall: resources[0].path = "TODO: the graph file"',
    'tool oldtool: reason = "TODO confirm: no tagged release was found"',
    'dataset cohort-thin: made_by[2] = "TODO"',
    'config alphacall-vcf: values.tree_type = "TODO"',
    'truth mother-child: shares.reference_data[0] = "TODO"',
]


def test_broken_declarations_half_written(project):
    root = project()
    for layer in ("ok/schema32", "broken/declarations-half-written"):
        shutil.copytree(TESTS / layer, root, dirs_exist_ok=True)
    env = os.environ | {"PYTHONPATH": str(TESTS.parent / "src")}
    command = [sys.executable, "-B", "-m", "harnesskit.cli", "bench", "check"]
    done = subprocess.run(
        [*command, "--root", str(root)], env=env, capture_output=True, text=True
    )
    assert (done.returncode, done.stderr) == (1, "")
    lines = [n for n in done.stdout.splitlines() if not n.startswith("warning: ")]
    assert lines == [
        *PROBLEMS,
        "placeholders:",
        *(f"  {item}" for item in PLACEHOLDERS),
        f"bench check: {len(PLACEHOLDERS)} placeholders, {len(PROBLEMS)} problems",
    ]
