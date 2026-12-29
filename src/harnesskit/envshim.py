"""Starts a tool with only the variables named. Run as a script with -I -S;
standard library only. Names are on the command line, values never: `ps`
shows one and not the other.

    envshim.py --keep NAME ... -- program argument ...

A name's value is taken from _HK_NAME where there is one: Python itself
rewrites LC_CTYPE as it starts, before this can read it.
"""

import os
import sys

ASIDE = "_HK_"


def main(argv):
    cut = argv.index("--")
    names, command = argv[1:cut:2], argv[cut + 1 :]
    given = os.environ
    env = {n: given.get(ASIDE + n, given.get(n)) for n in names}
    env = {n: value for n, value in env.items() if value is not None}
    try:
        os.execvpe(command[0], command, env)
    except OSError as error:
        print(f"{command[0]}: cannot be started: {error.strerror}", file=sys.stderr)
        return 127


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
