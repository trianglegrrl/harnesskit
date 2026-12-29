"""Which configuration runs on what `prepare` made, and under which name."""

import pytest
from test_runner import go, plain, use  # noqa: F401

from harnesskit import declare, runner


@pytest.mark.parametrize(
    "broken", ["config-named-as-its-tool", "config-named-as-its-tool-reversed"]
)
def test_broken_a_config_named_as_its_tool_shares_no_prepared_files(
    plain, tmp_path, broken
):
    """Config `full` uses the tool's prepare; the config named `subject`, as the
    tool is, has its own."""
    summary = go(plain(broken), tmp_path)
    assert summary.failed == 0
    calls = calls_of(summary, tmp_path / "results")
    (full,), (quick,) = calls["full"], calls["subject"]
    assert [line.split("\t")[2] for line in full.splitlines()[1:]] == [
        "CALL-A",
        "CALL-B",
        "CALL-C",
    ]
    assert {line.split("\t")[2] for line in quick.splitlines()[1:]} == {"CALL-A"}
    assert sorted(p["what"] for p in summary.preparation) == [
        "prepare of config-subject",
        "prepare of tool-subject",
    ]


def calls_of(summary, results):
    """Each configuration's distinct call files."""
    found = {}
    for record in summary.records:
        name = f"{record['order']:03d}-{record['config']}-r{record['repetition']}"
        text = (results / "runs" / name / "calls.tsv").read_text(encoding="utf-8")
        found.setdefault(record["config"], set()).add(text)
    return found


def test_broken_one_tool_prepare_installs_once_for_differing_configs(
    plain, tmp_path, monkeypatch
):
    """The tool's prepare may name no value and no tree, so neither is in what
    it installs: configs differing in them share one install."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    root = plain("tool-prepare-install-two-configs")
    summary = go(root, tmp_path)
    assert summary.failed == 0
    assert [p["what"] for p in summary.preparation] == ["prepare of tool-subject"]
    assert len({r["install"] for r in summary.records}) == 1


def test_configs_with_their_own_prepare_and_values_install_apart(
    plain, tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    root = plain("tool-prepare-install-two-configs")
    bench = root / "harness/bench.toml"
    own = 'prepare = ["python3", "tools/setup.py", "{artefact}", "{install}"]\n'
    text = bench.read_text(encoding="utf-8").replace(own, "")
    for mode in ('values = { mode = "1" }\n', 'values = { mode = "2" }\n'):
        text = text.replace(mode, mode + own)
    bench.write_text(text, encoding="utf-8")
    summary = go(root, tmp_path)
    assert summary.failed == 0
    by_config = {r["config"]: r["install"] for r in summary.records}
    assert len(set(by_config.values())) == 3  # two values, and another tree


def test_broken_a_tool_prepare_that_names_cpus_is_refused(plain):
    """It runs once for every config of the tool, so it may name nothing that
    differs between them: the first config's time would be shown for all."""
    root = plain()
    use(root, "tool-prepare-cpus")
    problems = declare.check(root)
    assert problems == ["tool subject: prepare uses unknown '{cpus}'"]


@pytest.mark.parametrize("name", ["cpus", "threads"])
def test_broken_an_own_prepare_that_names_a_number_installs_per_value(
    plain, tmp_path, monkeypatch, name
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    summary = go(plain(f"own-install-prepare-names-{name}"), tmp_path)
    assert summary.failed == 0
    assert [(p["what"], p["reused"]) for p in summary.preparation] == [
        ("prepare of config-one", False),
        ("prepare of config-two", False),
    ]
    assert len({r["install"] for r in summary.records}) == 2
    calls = calls_of(summary, tmp_path / "results")
    for config, number in (("one", "1"), ("two", "2")):
        (text,) = calls[config]
        assert all(line.endswith(f"-{number}") for line in text.splitlines()[1:])


def test_an_own_prepare_that_names_neither_number_installs_once(
    plain, tmp_path, monkeypatch
):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    summary = go(plain("own-install-prepare-names-neither"), tmp_path)
    assert summary.failed == 0
    assert len({r["install"] for r in summary.records}) == 1
    assert [p["reused"] for p in summary.preparation] == [False, True]


@pytest.mark.parametrize(
    ("broken", "configs"),
    [
        ("two-configs-prepare-install-and-work", ["main", "two"]),
        ("prepare-fills-install-and-work", ["main"]),
        ("prepare-fills-work-run-names-install", ["main"]),
    ],
)
def test_broken_a_prepare_into_work_with_an_install_is_refused(
    plain, tmp_path, monkeypatch, broken, configs
):
    """A reused install skips prepare, so {work} would be empty."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    root = plain()
    use(root, broken)
    problems = declare.check(root)
    assert [p.split(":")[0] for p in problems] == [f"config {c}" for c in configs]
    for problem in problems:
        assert "a reused install skips prepare, so {work} would be empty" in problem
        assert "write everything prepare makes under {install}" in problem
    with pytest.raises(runner.RunError, match="a reused install skips prepare"):
        go(root, tmp_path)


def test_a_prepare_into_work_with_no_install_works_twice(plain, tmp_path):
    root = plain("prepare-fills-work-only")
    for name in ("first", "second"):
        assert go(root, tmp_path, name=name).failed == 0
