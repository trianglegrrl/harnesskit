"""Runs inside a fresh control group: start the tool, wait, read the group's
peak before the group goes away. Run as a script with -I -S; standard library
only, and as little of it as possible, since the shim's memory is in the peak.

    cgshim.py REPORT PROC_CGROUP_FILE CGROUP_ROOT -- command...
"""

import json
import os
import signal
import sys
import time


def group_peak(proc_file, cgroup_root):
    """memory.peak of this process's cgroup v2 group, or None."""
    try:
        with open(proc_file, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        group = next(line[3:] for line in lines if line.startswith("0::"))
        path = os.path.join(cgroup_root, group.lstrip("/"), "memory.peak")
        with open(path, encoding="utf-8") as handle:
            return int(handle.read())
    except (OSError, StopIteration, ValueError):
        return None


def main(argv):
    report, proc_file, cgroup_root, _, *command = argv
    started = time.monotonic()
    pid = os.posix_spawnp(command[0], command, os.environ)
    _, status, usage = os.wait4(pid, 0)
    code = os.waitstatus_to_exitcode(status)
    result = {
        "exit_status": code,
        "wall_s": time.monotonic() - started,
        "cpu_s": usage.ru_utime + usage.ru_stime,
        "peak_bytes": group_peak(proc_file, cgroup_root),
    }
    with open(report, "w", encoding="utf-8") as handle:
        json.dump(result, handle)
    if code < 0:
        if -code != signal.SIGKILL:  # which cannot be, and need not be, reset
            signal.signal(-code, signal.SIG_DFL)
        os.kill(os.getpid(), -code)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
