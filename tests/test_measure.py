"""Measurement. The Linux control-group path is tested with fakes only."""

import json
import subprocess
import sys

import pytest

from harnesskit import cgshim, measure, measure_linux

TOOL = [sys.executable, "-c", "print('out')"]


def outcome_of(measurer, tmp_path, argv, timeout_s=30):
    return measurer.measure(
        argv, tmp_path, None, tmp_path / "out", tmp_path / "err", timeout_s
    )


def test_maxrss_units():
    assert measure.maxrss_bytes(1000, "darwin") == 1000
    assert measure.maxrss_bytes(1000, "linux") == 1024000


def test_portable_measurer(tmp_path):
    got = outcome_of(measure.PortableMeasurer(), tmp_path, TOOL)
    assert (got.exit_status, got.timed_out, got.publishable) == (0, False, False)
    assert got.wall_s > 0 and got.cpu_s > 0 and got.peak_bytes > 2**20
    assert (tmp_path / "out").read_text("utf-8") == "out\n"


def test_portable_measurer_exit_timeout_and_missing_program(tmp_path):
    portable = measure.PortableMeasurer()
    got = outcome_of(portable, tmp_path, [sys.executable, "-c", "raise SystemExit(3)"])
    assert got.exit_status == 3
    sleep = [sys.executable, "-c", "import time; time.sleep(30)"]
    got = outcome_of(portable, tmp_path, sleep, timeout_s=0.3)
    assert got.timed_out and got.wall_s < 10
    got = outcome_of(portable, tmp_path, ["no-such-program"])
    assert got.exit_status is None and "no-such-program" in got.error


@pytest.mark.parametrize(
    "platform, found, probe, expected",
    [
        ("linux", "/usr/bin/unshare", True, (["unshare", "-rn", "--"], "isolated")),
        ("linux", "/usr/bin/unshare", False, ([], "network not isolated")),
        ("linux", None, True, ([], "network not isolated")),
        ("darwin", "/usr/bin/unshare", True, ([], "network not isolated")),
    ],
)
def test_network_isolation(platform, found, probe, expected):
    got = measure.network_isolation(platform, lambda name: found, lambda argv: probe)
    assert got == expected


def test_systemd_command():
    command = measure_linux.SystemdMeasurer().command(["tool", "-x"], "hk-1", "/r.json")
    assert command[:8] == [
        "systemd-run", "--user", "--scope", "--quiet", "--collect",
        "-p", "MemoryAccounting=yes", "--unit=hk-1",
    ]  # fmt: skip
    assert command[8:] == [
        "--", sys.executable, "-I", "-S", cgshim.__file__, "/r.json",
        "/proc/self/cgroup", "/sys/fs/cgroup", "--", "tool", "-x",
    ]  # fmt: skip


def fake_cgroup(tmp_path, peak="12345678\n"):
    (tmp_path / "self").write_text("0::/user.slice/hk.scope\n", encoding="utf-8")
    folder = tmp_path / "sys" / "user.slice" / "hk.scope"
    folder.mkdir(parents=True)
    if peak:
        (folder / "memory.peak").write_text(peak, encoding="utf-8")
    return str(tmp_path / "self"), str(tmp_path / "sys")


def test_peak_of_a_group(tmp_path):
    assert cgshim.group_peak(*fake_cgroup(tmp_path)) == 12345678


@pytest.mark.parametrize("content", ["1:name=systemd:/x\n", "0::/absent\n", ""])
def test_no_peak_is_none(tmp_path, content):
    (tmp_path / "self").write_text(content, encoding="utf-8")
    assert cgshim.group_peak(str(tmp_path / "self"), str(tmp_path)) is None


def shim(tmp_path, *command):
    proc_file, root = fake_cgroup(tmp_path)
    report = tmp_path / "report.json"
    argv = [sys.executable, "-I", "-S", cgshim.__file__, str(report)]
    done = subprocess.run([*argv, proc_file, root, "--", *command])
    return done.returncode, json.loads(report.read_text("utf-8"))


def test_the_shim_reports_peak_and_keeps_the_exit_status(tmp_path):
    code, report = shim(tmp_path, sys.executable, "-c", "raise SystemExit(7)")
    assert code == 7
    assert (report["peak_bytes"], report["exit_status"]) == (12345678, 7)
    assert report["wall_s"] > 0 and report["cpu_s"] > 0


def test_the_shim_keeps_a_signal(tmp_path):
    # SIGKILL: a signal macOS writes no crash report for
    kill = "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"
    code, report = shim(tmp_path, sys.executable, "-c", kill)
    assert code == -9 and report["exit_status"] == -9


FAKE_SYSTEMD = '''#!{python}
import os, sys
args = sys.argv[1:]
rest = args[args.index("--") + 1 :]
rest[5], rest[6] = {proc!r}, {root!r}
os.execvp(rest[0], rest)
'''


def test_systemd_measurer_with_a_fake_systemd_run(tmp_path):
    proc_file, root = fake_cgroup(tmp_path)
    launcher = tmp_path / "systemd-run"
    text = FAKE_SYSTEMD.format(python=sys.executable, proc=proc_file, root=root)
    launcher.write_text(text, encoding="utf-8")
    launcher.chmod(0o755)
    measurer = measure_linux.SystemdMeasurer(str(launcher), stop=lambda unit: None)
    got = outcome_of(measurer, tmp_path, TOOL)
    assert (got.exit_status, got.peak_bytes, got.publishable) == (0, 12345678, True)
    assert got.method == "cgroup-v2"


def test_systemd_measurer_without_a_peak_is_not_publishable(tmp_path):
    launcher = tmp_path / "systemd-run"
    launcher.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    launcher.chmod(0o755)
    measurer = measure_linux.SystemdMeasurer(str(launcher), stop=lambda unit: None)
    got = outcome_of(measurer, tmp_path, TOOL)
    assert (got.exit_status, got.peak_bytes, got.publishable) == (1, None, False)


def test_availability():
    ok = lambda argv: True
    assert not measure_linux.available("darwin", lambda n: "/x", ok)
    assert not measure_linux.available("linux", lambda n: None, ok)
    assert measure_linux.available("linux", lambda n: "/x", ok)
