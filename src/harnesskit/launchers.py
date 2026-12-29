"""The launchers hk knows, and the options it knows take no separate value and
load no code. A project selects from these; anything else goes in a hashed
wrapper script."""

from __future__ import annotations

import re

_WRAPPER = "use a hashed wrapper script"
_JAVA = r"-Xm[xs]\d+[kKmMgG]?|-Xss\d+[kKmMgG]?|-XX:[+-][A-Za-z]\w*|-XX:[A-Za-z]\w*=\d+"
_R = ("--vanilla", "--no-save", "--no-restore", "--no-environ", "--no-site-file")
# (name, exact options, other options)
_KNOWN = (
    (r"python3(\.\d+)?|pypy3", "-I -E -s -S -u -B -O -OO".split(), ""),
    (r"java", ["-jar"], _JAVA),
    (r"Rscript", [*_R, "--no-init-file"], ""),
    (r"bash|sh|zsh", ["--norc", "--noprofile", "-e", "-u"], ""),
    (r"perl|ruby|node|php", [], ""),
)


def _known(name: str) -> tuple[list[str], str] | None:
    for pattern, exact, other in _KNOWN:
        if re.fullmatch(pattern, name):
            return exact, other
    return None


def problems(name: str, options: tuple[str, ...]) -> list[str]:
    """Why `[project.launchers]` may not say this; empty when it may."""
    known = _known(name)
    if known is None:
        return [f"launcher {name} is not one hk knows: {_WRAPPER}"]
    exact, other = known
    return [
        f"launcher {name} may not be given '{option}': {_WRAPPER}"
        for option in options
        if not (option in exact or (other and re.fullmatch(other, option, re.ASCII)))
    ]
