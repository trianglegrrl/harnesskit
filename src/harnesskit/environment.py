"""The environment of the processes hk runs for a project: a short list of the
caller's variables, those the declarations name, and nothing else."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping

BASE = ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "TZ")
_OWN = ("PATH", "HOME", "TMPDIR")  # always passed, so never declared
# names by which a runtime is told to load or run a file before the program
LOADING = frozenset(
    "BASH_ENV ENV PYTHONPATH PYTHONSTARTUP PYTHONHOME PYTHONUSERBASE PERL5OPT "
    "PERL5LIB PERL5DB RUBYOPT RUBYLIB NODE_OPTIONS NODE_PATH JAVA_TOOL_OPTIONS "
    "_JAVA_OPTIONS JDK_JAVA_OPTIONS CLASSPATH R_PROFILE R_PROFILE_USER R_ENVIRON "
    "R_ENVIRON_USER R_LIBS R_LIBS_USER R_LIBS_SITE LUA_INIT".split()
)
_LOADING_PREFIXES = ("LD_", "DYLD_", "LUA_INIT_")
# where libraries and runtimes are looked for: may be declared, and the value
# is recorded, since it can point a tool at code no hash covers
_SHOWN = ("PATH", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "JAVA_HOME", "CONDA_PREFIX")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ADDED = {"PYTHONDONTWRITEBYTECODE": "1"}


def problem(name: str) -> str:
    """Why a declaration may not name this variable, or ""."""
    if not _NAME.fullmatch(name):
        return f"'{name}' is not a variable's name"
    if name in _OWN:
        return f"'{name}' is passed already: do not declare it"
    if name in LOADING or (name.startswith(_LOADING_PREFIXES) and name not in _SHOWN):
        return f"'{name}' can load code: put this in a hashed wrapper script"
    return ""


def build(
    passed: Iterable[str], caller: Mapping[str, str] | None = None
) -> dict[str, str]:
    """All that a tool is given, names and values."""
    caller = os.environ if caller is None else caller
    kept = {name: caller[name] for name in (*BASE, *passed) if name in caller}
    return {**kept, **_ADDED}


def record(passed: Iterable[str]) -> dict:
    """What run.json says of an environment: every name, and the values only of
    where libraries and runtimes are looked for."""
    found = build(passed)
    shown = sorted(n for n in found if n in _SHOWN)
    return {"names": sorted(found), "values": {n: found[n] for n in shown}}
