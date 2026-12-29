"""Tracked files that changed after the lock and are in neither hash."""

import json

import pytest

from harnesskit import cli, export, lock, runner
from harnesskit.measure import PortableMeasurer

SYNONYMS = "harness/synonyms.tsv"


def strict(root):
    path = root / "harness/bench.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("[project]", "[project]\nstrict_tree = true", 1), encoding="utf-8"
    )


def meta(results):
    return json.loads((results / "run.json").read_text(encoding="utf-8"))


def synonyms_edited_after_the_run(benched, **kwargs):
    repo, results = benched("mapping-reads-undeclared", **kwargs)
    with open(repo.root / SYNONYMS, "a", encoding="utf-8") as handle:
        handle.write("H1b\tH1a\n")
    return repo, results


def wrapper_data_committed_after_the_lock(benched, tmp_path, **kwargs):
    repo, _ = benched("wrapper-reads-undeclared", **kwargs)
    (repo.root / "tools/s4.txt").write_text("J\n", encoding="utf-8")
    repo.commit("tweak")
    repo.push()
    results = tmp_path / "again"
    runner.run(repo.root, "accuracy", results, measurer=PortableMeasurer())
    return repo, results


def test_nothing_changed_is_an_empty_list(benched):
    repo, results = benched()
    document = export.export(repo.root, "accuracy", results)
    assert meta(results)["changed_since_lock"] == []
    assert document["changed_since_lock"] == []
    assert document["head"] == repo.git("rev-parse", "HEAD").strip()


def test_hashed_files_and_the_log_are_not_listed(benched):
    repo, results = benched()
    with open(repo.root / "METHOD_LOG.md", "a", encoding="utf-8") as handle:
        handle.write("\n## 2. A later note (2026-12-29)\n**Analysis:** accuracy\n")
    assert export.export(repo.root, "accuracy", results)["changed_since_lock"] == []


def test_broken_data_a_mapping_reads_is_named(benched, tmp_path, capsys):
    repo, results = synonyms_edited_after_the_run(benched)
    assert meta(results)["changed_since_lock"] == []
    out = tmp_path / "out"
    argv = ["bench", "export", "accuracy", "--root", str(repo.root)]
    assert cli.main([*argv, "--results", str(results), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert f"neither hash: if any shapes a result, add it to protocol_files: {SYNONYMS}" in printed
    document = json.loads((out / "export.json").read_text(encoding="utf-8"))
    assert document["changed_since_lock"] == [SYNONYMS]


def test_broken_data_a_wrapper_reads_is_named(benched, tmp_path):
    repo, results = wrapper_data_committed_after_the_lock(benched, tmp_path)
    assert meta(results)["changed_since_lock"] == ["tools/s4.txt"]
    document = export.export(repo.root, "accuracy", results)
    assert document["changed_since_lock"] == ["tools/s4.txt"]
    assert document["head"] == meta(results)["head"] != document["lock_commit"]


def test_a_change_undone_before_export_is_still_named(benched, tmp_path):
    repo, results = wrapper_data_committed_after_the_lock(benched, tmp_path)
    (repo.root / "tools/s4.txt").write_text("J1\n", encoding="utf-8")
    document = export.export(repo.root, "accuracy", results)
    assert document["changed_since_lock"] == ["tools/s4.txt"]


def test_broken_strict_tree_refuses_the_mapping_case(benched):
    repo, results = synonyms_edited_after_the_run(benched, prepare=strict)
    with pytest.raises(export.ExportError, match=f"strict_tree.*{SYNONYMS}"):
        export.export(repo.root, "accuracy", results)


def test_broken_strict_tree_refuses_the_wrapper_case(benched, tmp_path):
    repo, results = wrapper_data_committed_after_the_lock(
        benched, tmp_path, prepare=strict
    )
    with pytest.raises(export.ExportError, match="strict_tree.*tools/s4.txt"):
        export.export(repo.root, "accuracy", results)


def test_strict_tree_is_in_the_protocol_hash(benched):
    repo, _ = benched()
    strict(repo.root)
    assert "harness/bench.toml" in lock.verify(repo.root, "accuracy").protocol_changes


def test_export_from_a_worktree_at_the_runs_head(benched, tmp_path):
    """The README's way to export after the tree has moved on."""
    repo, results = benched()
    (repo.root / "mapping.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
    repo.commit("later work")
    with pytest.raises(export.ExportError):
        export.export(repo.root, "accuracy", results)
    at_run = tmp_path / "at-run"
    repo.git("worktree", "add", "-q", str(at_run), meta(results)["head"])
    document = export.export(at_run, "accuracy", results)
    assert document["changed_since_lock"] == []


def relock_after_a_change(benched, **kwargs):
    """Run, change what the mapping reads, then take a successor lock."""
    repo, results = benched("mapping-reads-undeclared", **kwargs)
    with open(repo.root / SYNONYMS, "a", encoding="utf-8") as handle:
        handle.write("H1b\tH1a\n")
    repo.commit("synonym")
    lock.add(repo.root, "accuracy", subject_only=True)
    repo.commit("second lock")
    repo.push()
    return repo, results


def test_broken_a_later_lock_hides_no_change(benched):
    repo, results = relock_after_a_change(benched)
    document = export.export(repo.root, "accuracy", results)
    assert document["changed_since_lock"] == [SYNONYMS]
    assert document["lock"] == meta(results)["lock"] == "accuracy"
    assert document["lock_commit"] == meta(results)["lock_commit"]


def test_broken_a_later_lock_does_not_pass_strict_tree(benched):
    repo, results = relock_after_a_change(benched, prepare=strict)
    with pytest.raises(export.ExportError, match=f"strict_tree.*{SYNONYMS}"):
        export.export(repo.root, "accuracy", results)


@pytest.mark.parametrize("commit", ["0" * 40, "--output=stolen", None])
def test_broken_a_lock_commit_the_repository_lacks_is_refused(benched, commit):
    repo, results = benched()
    path = results / "run.json"
    path.write_text(json.dumps(meta(results) | {"lock_commit": commit}), "utf-8")
    with pytest.raises(export.ExportError, match="lock commit .* not in this repository"):
        export.export(repo.root, "accuracy", results)
    assert not (repo.root / "stolen").exists()
