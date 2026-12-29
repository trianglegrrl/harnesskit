"""What was installed, and the platform, go into the export."""

import json
import platform
import shutil

import pytest

from harnesskit import export, runner
from harnesskit.measure import PortableMeasurer

HERE = {
    "os": platform.system(),
    "release": platform.release(),
    "arch": platform.machine(),
}


@pytest.fixture
def twice(benched, tmp_path, monkeypatch):
    """Two runs under one lock, between which the dependency changed."""
    dependency = tmp_path / "dependency"
    dependency.write_text("1.0\n", encoding="utf-8")
    monkeypatch.setenv("HK_REPO", str(dependency))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    repo, first = benched("install-takes-what-is-there")
    dependency.write_text("1.1\n", encoding="utf-8")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache2"))
    second = tmp_path / "second"
    runner.run(repo.root, "accuracy", second, measurer=PortableMeasurer())
    return repo, first, second


def installs(repo, results, config="subject"):
    document = export.export(repo.root, "accuracy", results)
    return document["configurations"][config]


def test_each_runs_install_is_recorded(twice):
    repo, first, second = twice
    one, two = installs(repo, first), installs(repo, second)
    assert sorted(one["install_sha256"]) == ["001-subject-r1", "004-subject-r2"]
    assert len(set(one["install_sha256"].values())) == 1
    assert set(one["install_sha256"].values()) != set(two["install_sha256"].values())
    assert installs(repo, first, "other")["install_sha256"] == {}


def test_the_platform_is_recorded_without_the_hostname(twice):
    repo, first, _ = twice
    assert installs(repo, first)["platform"] == HERE
    text = json.dumps(export.export(repo.root, "accuracy", first))
    assert not platform.node() or platform.node() not in text


def test_broken_two_installs_in_one_configuration(twice):
    repo, first, second = twice
    shutil.rmtree(first / "runs/004-subject-r2")
    shutil.copytree(second / "runs/004-subject-r2", first / "runs/004-subject-r2")
    why = "subject: .*install_sha256.*001-subject-r1.*004-subject-r2"
    with pytest.raises(export.ExportError, match=why):
        export.export(repo.root, "accuracy", first)


def test_broken_two_platforms_in_one_configuration(benched):
    repo, results = benched()
    path = results / "runs/004-subject-r2/record.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    record["platform"] = HERE | {"release": "0.0-other"}
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(export.ExportError, match="subject: .*platform.*0.0-other"):
        export.export(repo.root, "accuracy", results)


def prepare_times(document):
    return {
        row["config"]: row["prepare_wall_s"]
        for part in ("main", "secondary")
        for row in document[part]["performance"]
        if row["tool"] == "subject"
    }


def test_broken_a_reused_install_is_timed_for_each_config_that_uses_it(
    benched, tmp_path, monkeypatch
):
    """Two configs with the same prepare share one install; a later run reuses
    it from the cache. Both show its time, both times."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    repo, first = benched("two-configs-one-prepare")
    second = tmp_path / "second"
    runner.run(repo.root, "accuracy", second, measurer=PortableMeasurer())
    once = prepare_times(export.export(repo.root, "accuracy", first))
    again = prepare_times(export.export(repo.root, "accuracy", second))
    assert once == again
    assert set(once) == {"subject", "subject-2threads"}
    assert once["subject"] == once["subject-2threads"] > 0


def test_broken_each_config_exports_the_time_of_its_own_prepare(
    benched, tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    repo, results = benched("two-configs-prepare-names-threads")
    meta = json.loads((results / "run.json").read_text(encoding="utf-8"))
    own = {p["what"]: p["wall_s"] for p in meta["preparation"] if not p.get("reused")}
    assert prepare_times(export.export(repo.root, "accuracy", results)) == {
        "subject": own["prepare of config-subject"],
        "subject-2threads": own["prepare of config-subject-2threads"],
    }
