"""The real `unshare -rn`, end to end: every kind of declared command tries the
network and writes what happened. Skipped where the kit cannot cut the network."""

import json
import os
import shutil
import socket
import sys
from pathlib import Path

import pytest
from conftest import TESTS, Repo

from harnesskit import cli, hashing, measure, measure_linux

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or measure.network_isolation()[1] != measure.ISOLATED,
    reason="needs Linux where `unshare -rn` works",
)

# Put in front of the fixture's scripts. The name and the outside address are
# tried only by commands that must not reach them; a prepare tries the listener.
PROBE = """\
import errno, json, os, socket, sys


def _attempt(call, *args):
    try:
        call(*args)
    except socket.gaierror:
        return "gaierror"
    except OSError as error:
        return errno.errorcode.get(error.errno, type(error).__name__)
    return "reached"


def _connect(host, port):
    socket.create_connection((host, port), timeout=5).close()


_seen = {"uid": os.getuid()}
_seen["listener"] = _attempt(_connect, "127.0.0.1", int(os.environ["HK_PORT"]))
if "--prepare" not in sys.argv:
    _seen["outside"] = _attempt(_connect, "1.1.1.1", 443)
    _seen["name"] = _attempt(socket.getaddrinfo, "example.org", 443)
print("NET " + json.dumps(_seen, sort_keys=True), flush=True)
if {"--prepare", "--version"} & set(sys.argv):
    raise SystemExit(0)
"""


@pytest.fixture
def listener(monkeypatch):
    """A port on this machine's loopback that accepts connections."""
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(64)
        monkeypatch.setenv("HK_PORT", str(server.getsockname()[1]))
        yield


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def project(tmp_path: Path, required: bool, prepare_network: bool) -> Repo:
    """The scoring project, with a command of every kind, all of them probing."""
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / "score-project", root)
    bench = root / "harness/bench.toml"
    converter = root / "tools/convert.py"
    before = hashing.sha256_file(converter)
    for script in (converter, root / "tools/classifier.py"):
        script.write_text(PROBE + script.read_text("utf-8"), encoding="utf-8")
    edit(bench, before, hashing.sha256_file(converter))
    edit(bench, '"HK_MODE", ', '"HK_MODE", "HK_PORT", ')
    if required:
        remote = 'remote = "origin"'
        edit(bench, remote, f"{remote}\nrequire_network_isolation = true")
    version = 'version_cmd = ["python3", "{}", "--version"]'
    edit(bench, 'version = "1.0"', version.format("tools/classifier.py"))
    edit(bench, 'run = ["python3", "{artefact}", "{input}", "{output}"]',
         'run = ["python3", "{artefact}", "{input}", "{output}"]\n'
         + version.format("{artefact}"))  # fmt: skip
    prepare = 'prepare = ["python3", "tools/classifier.py", "--prepare"]'
    if prepare_network:
        prepare += "\nprepare_network = true"
    edit(bench, "timeout_s = 30", f"timeout_s = 30\n{prepare}")
    edit(bench, "threads = 1", "threads = 1\ncpus = 1")  # pinned under unshare
    return Repo(root, tmp_path / "remote.git")


def seen(text: str) -> dict:
    (line,) = [n for n in text.splitlines() if n.startswith("NET ")]
    return json.loads(line.removeprefix("NET "))


def cut_off(found: dict) -> None:
    """Nothing is reached from inside: not the listener, not an outside address
    (no route at all, so no packet left), not a name."""
    assert found["listener"] == "ENETUNREACH"
    assert found["outside"] == "ENETUNREACH"
    assert found["name"] == "gaierror"
    assert found["uid"] == 0  # `unshare -r`: the caller is root inside


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("required", "prepare_network"), [(False, False), (True, False), (True, True)]
)
def test_the_network_is_cut_for_every_command(
    tmp_path, monkeypatch, listener, required, prepare_network
):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    repo = project(tmp_path, required, prepare_network)
    results, out = tmp_path / "results", tmp_path / "out"
    hk = lambda *words: cli.main([*words, "--root", str(repo.root)])  # noqa: E731
    where = ["accuracy", "--results", str(results)]
    repo.commit("declare")
    assert hk("lock", "add", "accuracy") == 0
    repo.commit("lock")
    repo.push()
    assert hk("bench", "run", *where) == 0
    assert hk("bench", "export", *where, "--out", str(out)) == 0

    meta = load(results / "run.json")
    line = "isolated"
    if prepare_network:
        line = "isolated; prepare of subject had the network"
    assert meta["network"] == line
    assert meta["prepare_network"] == {"subject": prepare_network}
    assert meta["isolated"] == {
        "run": True,
        "prepare": not prepare_network,
        "conversion": True,
        "version_cmd": True,
    }
    document = load(out / "export.json")
    assert document["network"] == [line]
    assert {r["prepare_network"] for r in document["isolation"].values()} == (
        {prepare_network, False}
    )
    (memory,) = [c for c in document["criteria"] if c["measure"] == "peak_mb"]
    judged = not memory["verdict"].startswith("cannot be evaluated")
    assert judged == measure_linux.available()  # only a cgroup peak is published

    records = [load(p) for p in sorted(results.glob("runs/*/record.json"))]
    assert len(records) == 6 and not any(r["reason"] for r in records)
    for run in sorted(results.glob("runs/*")):
        cut_off(seen((run / "out/log.stdout").read_text(encoding="utf-8")))
        written = run / "out/output"
        assert written.stat().st_uid == os.getuid()  # the uid maps back
    logs = [p for p in results.rglob("*.log") if "NET " in p.read_text("utf-8")]
    found = {p.name: seen(p.read_text("utf-8")) for p in logs}
    prepared = found.pop("tool-subject.log")
    assert prepared["listener"] == ("reached" if prepare_network else "ENETUNREACH")
    (converted,) = found.values()
    cut_off(converted)
    (version,) = {r["tool_version"] for r in records if r["tool"] == "subject"}
    cut_off(seen(version))

    pinned = [r["pinned"] for r in records if r["config"] == "subject"]
    assert pinned and all(p != "not pinned" for p in pinned)
    for step in meta["preparation"]:
        if step.get("converter"):  # the converter's own version_cmd
            cut_off(seen(step["tool_version"]))
    cgroup = measure_linux.available()  # the scope goes around `unshare`
    method = "cgroup-v2" if cgroup else "largest-process"
    assert {r["memory_method"] for r in records} == {method}
    assert {r["publishable"] for r in records} == {cgroup}
