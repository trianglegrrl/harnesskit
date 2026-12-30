"""A file no hash holds, beside one a hash does hold: a cache a tool wrote, an
index beside an input. A tool may read it, so a first run and a later one are
not alike. It is recorded and warned of, never flagged."""

import json

from test_runner import commit_lock_push, fresh, go, plain  # noqa: F401

from harnesskit import cli, export, runner

KEY = "unhashed_beside_hashed"


def stored(summary):
    return json.loads((summary.results / "run.json").read_text("utf-8"))[KEY]


def test_a_clean_run_finds_none(fresh, tmp_path):
    """Tracked files and hashed ones beside an artefact are not named."""
    fresh.commit("project")
    summary = go(fresh.root, tmp_path)
    assert summary.beside == {"at_start": [], "appeared": []}
    assert stored(summary) == {"at_start": [], "appeared": []}


def test_broken_a_file_beside_a_hashed_one_when_the_run_begins_is_recorded(
    fresh, tmp_path
):
    fresh.commit("project")
    (fresh.root / "trees/tree.txt.cache").write_text("left by a run\n", "utf-8")
    (fresh.root / "data/index").mkdir()
    (fresh.root / "elsewhere").mkdir()
    (fresh.root / "elsewhere/notes.txt").write_text("no hashed file here\n", "utf-8")
    summary = go(fresh.root, tmp_path)
    found = {"at_start": ["data/index/", "trees/tree.txt.cache"], "appeared": []}
    assert stored(summary) == found
    assert (summary.failed, summary.flagged) == (0, 0)


def test_broken_a_file_a_run_leaves_beside_a_hashed_one_is_recorded_with_the_run(
    fresh, tmp_path, monkeypatch
):
    fresh.commit("project")
    monkeypatch.setenv("HK_MARKER", str(fresh.root / "trees/tree.idx"))
    summary = go(fresh.root, tmp_path)
    first = summary.records[0]
    name = f"001-{first['config']}-r1"
    assert (tmp_path / "results/runs" / name).is_dir()
    assert stored(summary) == {
        "at_start": [],
        "appeared": [{"path": "trees/tree.idx", "after_run": name}],
    }
    assert summary.flagged == 0


def test_a_scored_run_records_an_ignored_cache_and_is_not_refused(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text("*.cache\n", encoding="utf-8")
    commit_lock_push(fresh)
    (fresh.root / "trees/tree.txt.cache").write_text("left by a run\n", "utf-8")
    summary = go(fresh.root, tmp_path, pilot=False)
    assert stored(summary)["at_start"] == ["trees/tree.txt.cache"]
    assert (summary.failed, summary.flagged) == (0, 0)


def test_a_project_outside_git_is_not_looked_at(plain, tmp_path):
    """Without git a cache cannot be told from a source file."""
    summary = go(plain(), tmp_path)
    assert summary.beside is None and stored(summary) is None


def test_the_terminal_warns_of_both(fresh, tmp_path, monkeypatch, capsys):
    fresh.commit("project")
    (fresh.root / "trees/tree.txt.cache").write_text("left by a run\n", "utf-8")
    monkeypatch.setenv("HK_MARKER", str(fresh.root / "trees/tree.idx"))
    results = tmp_path / "results"
    args = ["bench", "run", "speed", "--pilot", "--root", str(fresh.root)]
    assert cli.main([*args, "--results", str(results)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert (
        "warning: beside hashed files when the run began, and in no hash: "
        "trees/tree.txt.cache (a tool may read it: a first run and a later one "
        "are then not alike)"
    ) in out
    assert any(
        line.startswith("warning: appeared beside hashed files during the run: "
                        "trees/tree.idx (after 001-")
        for line in out
    )


def test_the_export_carries_what_the_run_recorded(benched):
    repo, results = benched()
    document = export.export(repo.root, "accuracy", results)
    assert document[KEY] == {"at_start": [], "appeared": []}


def test_broken_a_file_left_by_a_version_command_is_put_down_to_its_run(
    fresh, tmp_path, monkeypatch
):
    """The version is read after a config's first run, so the file is there
    before the second begins."""
    fresh.commit("project")
    said = runner._version

    def leaving_a_cache(*args, **kwargs):
        (fresh.root / "trees/tree.cache").write_text("x\n", encoding="utf-8")
        return said(*args, **kwargs)

    monkeypatch.setattr(runner, "_version", leaving_a_cache)
    summary = go(fresh.root, tmp_path)
    assert stored(summary)["appeared"] == [
        {"path": "trees/tree.cache", "after_run": "001-main-r1"}
    ]
