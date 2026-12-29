"""What is re-checked between samples, and what a tool finds in its directory."""

import os
from pathlib import Path

import pytest
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fake,
    fresh,
    go,
    plain,
    ran,
    use,
)

from harnesskit import hashing, mirror, runexec, runner, stamps
from harnesskit.declare_model import Artefact

TESTS = Path(__file__).parent


def test_a_full_check_is_made_only_when_a_stat_differs(tmp_path):
    held = tmp_path / "held"
    held.write_text("abc", encoding="utf-8")
    seen = []
    check = stamps.between(
        lambda: seen.append("full"), lambda: seen.append("head"), [held]
    )
    check()
    check()
    assert seen == ["head", "head"]
    held.write_text("abcd", encoding="utf-8")
    check()
    check()
    assert seen == ["head", "head", "head", "full", "head"]
    held.unlink()
    check()
    assert seen[-2:] == ["head", "full"]


def one_at_a_time(root):
    edit(root, "timeout_s = 30", 'timeout_s = 30\ninvocation = "per-sample"')
    edit(root, 'manifest = "data/cohort.sha256"\n\n[[config]]', 'manifest = "data/per.sha256"\nsample_files = "data/files.tsv"\n\n[[config]]')


@pytest.fixture
def between(plain, tmp_path, monkeypatch):
    root = plain()
    use(root, "run-rewrites-between-samples")
    one_at_a_time(root)
    monkeypatch.setenv("HK_LOG", str(tmp_path / "log"))
    return root


def called(tmp_path):
    return (tmp_path / "log").read_text(encoding="utf-8").split()


def test_every_sample_runs_when_nothing_changes(between, tmp_path):
    assert go(between, tmp_path).failed == 0
    assert called(tmp_path) == ["S1", "S2", "S3"] * 2


def test_broken_rewrite_between_samples_stops_at_once(between, tmp_path, monkeypatch):
    monkeypatch.setenv("HK_MODE", "longer")
    with pytest.raises(runner.RunError, match="tools/model.txt.*changed"):
        go(between, tmp_path)
    assert called(tmp_path) == ["S1"]


def test_broken_rewrite_that_keeps_size_and_mtime_is_seen_by_ctime(
    between, tmp_path, monkeypatch
):
    monkeypatch.setenv("HK_MODE", "same")
    with pytest.raises(runner.RunError, match="tools/model.txt.*changed"):
        go(between, tmp_path)
    assert called(tmp_path) == ["S1"]
    assert not list((tmp_path / "results").rglob("record.json"))


def test_the_stamp_sees_a_change_of_mode(tmp_path):
    held = tmp_path / "held"
    held.write_text("abc", encoding="utf-8")
    seen = []
    check = stamps.between(lambda: seen.append("full"), lambda: None, [held])
    held.chmod(0o700)
    check()
    assert seen == ["full"]


def test_broken_parser_rewritten_between_samples(plain, tmp_path, monkeypatch):
    root = plain()
    use(root, "run-parser-rewritten-between-samples")
    one_at_a_time(root)
    monkeypatch.setenv("HK_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("HK_MODE", "parser")
    monkeypatch.setenv("HK_PLANT", str(root / "project_bench.py"))
    # with the stat check blind, only hashing before each parse can see it
    monkeypatch.setattr(stamps, "_stamp", lambda path: None)
    parsed_ = []
    real = runexec.declare.import_function
    monkeypatch.setattr(
        runexec.declare,
        "import_function",
        lambda *a: parsed_.append(a) or real(*a),
    )
    with pytest.raises(runner.RunError, match="project_bench.py.*changed"):
        go(root, tmp_path)
    assert called(tmp_path) == ["S1"]
    assert len(parsed_) == 1  # the check before the run; no output was parsed


def test_broken_module_planted_two_directories_deep(fresh, tmp_path, monkeypatch):
    folder = TESTS / "broken/run-module-planted-deep"
    ignore = (folder / "ignore.txt").read_text(encoding="utf-8")
    (fresh.root / ".gitignore").write_text(ignore, encoding="utf-8")
    use(fresh.root, "run-module-planted-deep")
    plant(fresh.root, "deep/er/keep.txt")
    one_at_a_time(fresh.root)
    commit_lock_push(fresh)
    monkeypatch.setenv("HK_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("HK_MODE", "plant")
    monkeypatch.setenv("HK_PLANT", str(fresh.root / "deep/er/mod.py"))
    with pytest.raises(runner.RunError, match="not tracked.*deep/er/mod.py"):
        go(fresh.root, tmp_path, pilot=False)
    assert called(tmp_path) == ["S1"]


def test_broken_module_planted_between_samples(
    fresh, tmp_path, monkeypatch
):
    (fresh.root / ".gitignore").write_text("json.py\n", encoding="utf-8")
    fake(fresh.root, "rewrites_between")
    one_at_a_time(fresh.root)
    commit_lock_push(fresh)
    monkeypatch.setenv("HK_LOG", str(tmp_path / "log"))
    monkeypatch.setenv("HK_MODE", "plant")
    monkeypatch.setenv("HK_PLANT", str(fresh.root / "json.py"))
    with pytest.raises(runner.RunError, match="not tracked.*json.py"):
        go(fresh.root, tmp_path, pilot=False)
    assert called(tmp_path) == ["S1"]


def plant(root, rel):
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text("", encoding="utf-8")


def planted(fresh, name):
    folder = TESTS / "broken" / name
    ignore = (folder / "ignore.txt").read_text(encoding="utf-8")
    (fresh.root / ".gitignore").write_text(ignore, encoding="utf-8")
    commit_lock_push(fresh)
    for rel in (folder / "plant.txt").read_text(encoding="utf-8").split():
        plant(fresh.root, rel)


def test_broken_undeclared_virtualenv(fresh, tmp_path):
    planted(fresh, "run-venv-undeclared")
    with pytest.raises(runner.RunError, match="shadow/mod.py"):
        go(fresh.root, tmp_path, pilot=False)


@pytest.mark.parametrize("folder", [".venv", "my-env"])
def test_broken_module_in_a_directory_with_no_identifier_name(fresh, tmp_path, folder):
    (fresh.root / ".gitignore").write_text(f"{folder}/\n", encoding="utf-8")
    commit_lock_push(fresh)
    plant(fresh.root, f"{folder}/lib/mod.py")
    with pytest.raises(runner.RunError, match=f"{folder}/lib/mod.py"):
        go(fresh.root, tmp_path, pilot=False)


def test_a_declared_virtualenv_may_sit_anywhere(fresh, tmp_path):
    (fresh.root / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    edit(fresh.root, 'remote = "origin"', 'remote = "origin"\nignore_dirs = [".venv"]')
    commit_lock_push(fresh)
    plant(fresh.root, ".venv/lib/mod.py")
    assert go(fresh.root, tmp_path, pilot=False).failed == 0


@pytest.mark.parametrize("folder", ["my-tools", ".local"])
def test_broken_module_beside_tracked_files_is_seen(fresh, tmp_path, folder):
    (fresh.root / ".gitignore").write_text("mod.py\n", encoding="utf-8")
    plant(fresh.root, f"{folder}/kept.txt")
    commit_lock_push(fresh)
    plant(fresh.root, f"{folder}/mod.py")
    with pytest.raises(runner.RunError, match=f"{folder}/mod.py"):
        go(fresh.root, tmp_path, pilot=False)


def test_broken_package_dressed_as_a_virtualenv(fresh, tmp_path):
    folder = TESTS / "broken/run-venv-lookalike-package"
    ignore = (folder / "ignore.txt").read_text(encoding="utf-8")
    (fresh.root / ".gitignore").write_text(ignore, encoding="utf-8")
    commit_lock_push(fresh)
    for rel in (folder / "plant.txt").read_text(encoding="utf-8").split():
        plant(fresh.root, rel)
    with pytest.raises(runner.RunError, match="shadow/__init__.py"):
        go(fresh.root, tmp_path, pilot=False)


IN_OWN_DIR = 'timeout_s = 30\ncwd = "{artefact_dir}"'


def test_broken_unhashed_file_beside_the_artefact_is_not_there(plain, tmp_path):
    root = plain()
    use(root, "run-unhashed-neighbour")
    edit(root, "timeout_s = 30", IN_OWN_DIR)
    summary = go(root, tmp_path)
    assert (summary.failed, ran(tmp_path)) == (2, False)


def test_version_cmd_sees_only_verified_files_too(plain, tmp_path):
    root = plain()
    use(root, "run-unhashed-neighbour")
    fake(root, "good")
    listing = "import os\nprint(' '.join(sorted(os.listdir('.'))))\n"
    (root / "tools/version.py").write_text(listing, encoding="utf-8")
    edit(root, 'version = "1.0"', 'version_cmd = ["python3", "tools/version.py"]')
    edit(root, "timeout_s = 30", IN_OWN_DIR)
    edit(root, 'inclusion_rule = "Runs offline."', 'inclusion_rule = "Runs offline."\nprotocol_files = ["tools/version.py"]')
    record = go(root, tmp_path).records[0]
    assert record["tool_version"] == "classifier.py model.txt version.py"


def test_a_directory_artefact_is_mirrored_by_its_manifest(tmp_path):
    own = tmp_path / "project/tool"
    for rel in ("a.txt", "sub/b.txt", "stray.txt", "sub/stray.py"):
        plant(tmp_path / "project", f"tool/{rel}")
    manifest = "".join(f"{'0' * 64}  {rel}\n" for rel in ("a.txt", "sub/b.txt"))
    (tmp_path / "project/tool.sha256").write_text(manifest, encoding="utf-8")
    artefact = Artefact("tool", "", manifest="tool.sha256")
    files = mirror.verified(tmp_path / "project", [artefact], ())
    made = mirror.mirrored(own, files, tmp_path)
    found = sorted(p.relative_to(made).as_posix() for p in made.rglob("*"))
    assert found == ["a.txt", "sub", "sub/b.txt"]
    assert not os.path.islink(made / "sub") and os.path.islink(made / "sub/b.txt")


@pytest.mark.parametrize("invocation", ["batch", "per-sample"])
@pytest.mark.parametrize("public", [True, False])
def test_logs_of_private_data_are_not_kept(plain, tmp_path, invocation, public):
    root = plain()
    if invocation == "per-sample":
        one_at_a_time(root)
    flag = "true" if public else "false"
    edit(root, "public = true", f"public = {flag}\npilot_only = true")
    (root / "tools/note.py").write_text("print('prepared S1')\n", encoding="utf-8")
    edit(root, 'inclusion_rule = "Runs offline."', 'inclusion_rule = "Runs offline."\nprotocol_files = ["tools/note.py"]')
    edit(root, "timeout_s = 30", 'timeout_s = 30\nprepare = ["python3", "tools/note.py"]')
    assert go(root, tmp_path).failed == 0
    kept = [
        p.name
        for p in (tmp_path / "results").rglob("*")
        if p.is_file() and (p.suffix in (".log", ".err", ".stdout", ".stderr"))
    ]
    assert bool(kept) is public


def test_broken_manifest_that_points_outside(tmp_path):
    with pytest.raises(hashing.HashError, match="line 1"):
        hashing.read_manifest(TESTS / "broken/manifest-parent-entry/entries.sha256")


def test_broken_mirror_of_a_path_that_climbs_out(tmp_path):
    plant(tmp_path, "tool/a.txt")
    plant(tmp_path, "outside.py")
    climbing = tmp_path / "tool/../outside.py"
    with pytest.raises(hashing.HashError, match=r"'\.\.'"):
        mirror.mirrored(tmp_path / "tool", [climbing], tmp_path)
    assert not list(tmp_path.glob("hk-cwd-*/**/*.py"))
