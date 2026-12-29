"""Peak memory of a whole process tree with cgroup v2 and systemd-run.

Written from systemd-run(1) and the kernel's cgroup-v2 documentation
(memory.peak, Linux 5.19 or later).

Run on Linux (Ubuntu, kernel 7.0, systemd 255, Python 3.12, commit c813267),
SystemdMeasurer called directly: the peak of a parent and child together, a
non-zero exit status passed through, and a time limit that killed the command,
gave no peak and left no scope. A whole `hk bench run`, with envshim, taskset
and unshare under the scope, is tests/test_isolation_linux.py. The unit tests
of this module use fakes.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from harnesskit import cgshim
from harnesskit.measure import Outcome, run_group, succeeds

_PROC_CGROUP = "/proc/self/cgroup"
_CGROUP_ROOT = "/sys/fs/cgroup"


def _stop_unit(unit: str) -> None:
    """Kill what is left in the scope; it is gone already after a clean run."""
    succeeds(["systemctl", "--user", "kill", "--signal=KILL", f"{unit}.scope"])


def available(
    platform: str = sys.platform,
    which: Callable[[str], str | None] = shutil.which,
    probe: Callable[[list[str]], bool] = succeeds,
) -> bool:
    if platform != "linux" or not which("systemd-run"):
        return False
    scope = ["systemd-run", "--user", "--scope", "--quiet", "--collect"]
    return probe([*scope, "-p", "MemoryAccounting=yes", "--", "true"])


class SystemdMeasurer:
    method = "cgroup-v2"

    def __init__(
        self,
        launcher: str = "systemd-run",
        stop: Callable[[str], None] = _stop_unit,
    ):
        self._launcher = launcher
        self._stop = stop

    def command(self, argv: list[str], unit: str, report: str) -> list[str]:
        """--scope runs the command itself, so the caller's pipes and exit
        status are the tool's; --collect drops the unit even if it failed."""
        return [
            self._launcher, "--user", "--scope", "--quiet", "--collect",
            "-p", "MemoryAccounting=yes", f"--unit={unit}", "--",
            sys.executable, "-I", "-S", cgshim.__file__,
            report, _PROC_CGROUP, _CGROUP_ROOT, "--", *argv,
        ]  # fmt: skip

    def measure(self, argv, cwd, env, stdout, stderr, timeout_s) -> Outcome:
        unit = f"hk-{uuid.uuid4().hex}"
        with tempfile.TemporaryDirectory() as folder:
            report = Path(folder) / "report.json"
            command = self.command(argv, unit, str(report))
            try:
                used = run_group(command, cwd, env, stdout, stderr, timeout_s)
            except OSError as error:
                return Outcome(
                    None, False, 0.0, 0.0, None, False, self.method, str(error)
                )
            finally:
                self._stop(unit)
            found = (
                json.loads(report.read_text(encoding="utf-8"))
                if report.is_file()
                else {}
            )
        peak = found.get("peak_bytes")
        return Outcome(
            used.exit_status,
            used.timed_out,
            found.get("wall_s", used.wall_s),
            found.get("cpu_s", used.cpu_s),
            peak,
            peak is not None,
            self.method,
        )
