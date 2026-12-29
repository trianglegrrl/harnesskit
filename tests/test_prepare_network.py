"""A prepare that must download says so, and only it runs with the network."""

import json

import pytest
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fresh,
    go,
    plain,
)
from test_isolation_everywhere import fake_isolation

from harnesskit import declare, lock

@pytest.fixture(autouse=True)
def own_cache(tmp_path, monkeypatch):
    """Installs are kept in the user's cache: these are kept here instead."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


PREPARE = "import pathlib, sys\npathlib.Path(sys.argv[1], 'fetched').write_text('x')\n"
TIMEOUT = "timeout_s = 30"
INTO = 'prepare = ["python3", "tools/fetch.py", "{install}"]'


def preparing(root, keys=""):
    (root / "tools/fetch.py").write_text(PREPARE, encoding="utf-8")
    listed = 'inclusion_rule = "Runs offline."'
    edit(root, listed, f'{listed}\nprotocol_files = ["tools/fetch.py"]')
    edit(root, TIMEOUT, f"{TIMEOUT}\n{INTO}{keys}")


def required(root):
    remote = 'remote = "origin"'
    edit(root, remote, f"{remote}\nrequire_network_isolation = true")


def wrapped(log):
    lines = log.read_text(encoding="utf-8").splitlines()
    prepares = [line for line in lines if "tools/fetch.py" in line]
    return prepares, [line for line in lines if "classifier.py" in line]


def run_json(tmp_path):
    return json.loads((tmp_path / "results/run.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("network", [True, False])
def test_only_a_prepare_that_says_so_has_the_network(
    fresh, tmp_path, monkeypatch, network
):
    preparing(fresh.root, "\nprepare_network = true" if network else "")
    required(fresh.root)
    log = fake_isolation(tmp_path, monkeypatch)
    commit_lock_push(fresh)
    summary = go(fresh.root, tmp_path, pilot=False)
    assert summary.failed == 0
    prepares, runs = wrapped(log)
    assert bool(prepares) is not network and runs
    meta = run_json(tmp_path)
    assert meta["prepare_network"] == {"subject": network}
    assert meta["isolated"]["prepare"] is not network and meta["isolated"]["run"]
    (manifest,) = (tmp_path / "results/install").glob("*.sha256")
    assert "fetched" in manifest.read_text(encoding="utf-8")


def test_broken_prepare_that_fails_isolated_names_the_key(
    plain, tmp_path, monkeypatch
):
    root = plain()
    preparing(root)
    (root / "tools/fetch.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
    fake_isolation(tmp_path, monkeypatch)
    reason = go(root, tmp_path).records[0]["reason"]
    assert "prepare failed" in reason and "prepare_network = true" in reason


def test_broken_prepare_network_changed_after_the_lock(fresh):
    preparing(fresh.root)
    commit_lock_push(fresh)
    edit(fresh.root, INTO, f"{INTO}\nprepare_network = true")
    assert "harness/bench.toml" in lock.verify(fresh.root, "speed").protocol_changes


def test_broken_prepare_network_that_is_not_a_bool(plain):
    root = plain()
    edit(root, TIMEOUT, f'{TIMEOUT}\nprepare_network = "yes"')
    assert any("'prepare_network' must be" in p for p in declare.check(root))
