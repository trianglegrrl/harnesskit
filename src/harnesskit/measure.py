"""Run one process and measure it: the interface and the portable way."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

NOT_ISOLATED = "network not isolated"
ISOLATED = "isolated"
_USERNS = "/proc/sys/kernel/apparmor_restrict_unprivileged_userns"


class IsolationError(Exception):
    """A project requires network isolation and it cannot be had."""


@dataclass(frozen=True)
class Outcome:
    exit_status: int | None
    timed_out: bool
    wall_s: float
    cpu_s: float
    peak_bytes: int | None
    publishable: bool
    method: str
    error: str = ""


@dataclass(frozen=True)
class Usage:
    exit_status: int
    timed_out: bool
    wall_s: float
    cpu_s: float
    maxrss_bytes: int


class Measurer(Protocol):
    def measure(
        self,
        argv: list[str],
        cwd: Path,
        env: Mapping[str, str] | None,
        stdout: Path,
        stderr: Path,
        timeout_s: float,
    ) -> Outcome: ...


def maxrss_bytes(value: int, platform: str = sys.platform) -> int:
    """ru_maxrss is in bytes on macOS and in kilobytes on Linux."""
    return value if platform == "darwin" else value * 1024


def _kill_group(group: int) -> None:
    try:
        os.killpg(group, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass  # gone already (macOS answers EPERM for a group of zombies)


def run_group(
    argv: list[str],
    cwd: Path,
    env: Mapping[str, str] | None,
    stdout: Path,
    stderr: Path,
    timeout_s: float,
) -> Usage:
    """A child in its own process group, which is killed whole when it ends."""
    with open(stdout, "wb") as out, open(stderr, "wb") as err:
        started = time.monotonic()
        child = subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            start_new_session=True,
        )
        expired = threading.Event()
        timer = threading.Timer(
            timeout_s, lambda: (expired.set(), _kill_group(child.pid))
        )
        timer.start()
        try:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        finally:
            timer.cancel()
            _kill_group(child.pid)
            child.wait()
        wall = time.monotonic() - started
    return Usage(
        exit_status=child.returncode,
        timed_out=expired.is_set() and child.returncode < 0,
        wall_s=wall,
        cpu_s=usage.ru_utime + usage.ru_stime,
        maxrss_bytes=maxrss_bytes(usage.ru_maxrss),
    )


class PortableMeasurer:
    """os.wait4: the largest single process, never publishable."""

    method = "largest-process"

    def measure(self, argv, cwd, env, stdout, stderr, timeout_s) -> Outcome:
        try:
            used = run_group(argv, cwd, env, stdout, stderr, timeout_s)
        except OSError as error:
            return Outcome(None, False, 0.0, 0.0, None, False, self.method, str(error))
        return Outcome(
            used.exit_status,
            used.timed_out,
            used.wall_s,
            used.cpu_s,
            used.maxrss_bytes,
            False,
            self.method,
        )


def succeeds(argv: list[str]) -> bool:
    try:
        done = subprocess.run(argv, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def network_isolation(
    platform: str = sys.platform,
    which: Callable[[str], str | None] = shutil.which,
    probe: Callable[[list[str]], bool] = succeeds,
) -> tuple[list[str], str]:
    """The command prefix that cuts the network, and what to record."""
    if platform == "linux" and which("unshare") and probe(["unshare", "-rn", "true"]):
        return ["unshare", "-rn", "--"], ISOLATED
    return [], NOT_ISOLATED


def isolation(required: bool) -> tuple[tuple[str, ...], str]:
    """The prefix for every command a project declares, and what to record; one
    probe, on which a requirement is judged."""
    prefix, network = network_isolation()
    if required and network != ISOLATED:
        why = isolation_reason()
        raise IsolationError(f"this project requires network isolation: {why}")
    return tuple(prefix), network


def _userns_setting() -> str:
    try:
        return Path(_USERNS).read_text(encoding="utf-8")
    except OSError:
        return ""


def isolation_reason(
    platform: str = sys.platform,
    which: Callable[[str], str | None] = shutil.which,
    setting: Callable[[], str] = _userns_setting,
) -> str:
    """For a person: why network_isolation() found no way."""
    if platform != "linux":
        return f"hk cuts the network with unshare, on Linux only, not {platform}"
    if not which("unshare"):
        return "unshare is not found on PATH"
    if setting().strip() == "1":
        sysctl = "kernel.apparmor_restrict_unprivileged_userns"
        return f"`unshare -rn` fails here; the sysctl {sysctl} is 1"
    return "`unshare -rn` fails here: are user namespaces enabled?"
