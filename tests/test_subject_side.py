"""Code that is in the subject hash, or in no hash: watched between samples,
named at lock add, and refused when it was imported without being held."""

import json

import pytest
from test_runner import (  # noqa: F401
    commit_lock_push,
    edit,
    fresh,
    go,
    plain,
    ran,
)

from harnesskit import cli, declare, held, lock, runexec, runner

REMOTE = 'remote = "origin"'
EDITS = "import os\nif os.environ.get('HK_EDIT'):\n"
EDITS += "    open(os.environ['HK_EDIT'], 'a').write('#\\n')\n"


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def parser_starts_with(root, lines):
    parser = root / "project_bench.py"
    parser.write_text(lines + parser.read_text("utf-8"), encoding="utf-8")


def project(key):
    return f"{REMOTE}\n{key}"


@pytest.mark.parametrize("invocation", ["batch", "per-sample"])
def test_broken_subject_code_edited_mid_run(fresh, tmp_path, monkeypatch, invocation):
    root = fresh.root
    write(root, "helper.py", "X = 1\n")
    classifier = root / "tools/classifier.py"
    classifier.write_text(EDITS + classifier.read_text("utf-8"), encoding="utf-8")
    if invocation == "per-sample":
        edit(root, "timeout_s = 30", 'timeout_s = 30\ninvocation = "per-sample"')
        old = 'manifest = "data/cohort.sha256"\n\n[[config]]'
        new = 'manifest = "data/per.sha256"\nsample_files = "data/files.tsv"\n\n[[config]]'
        edit(root, old, new)
    commit_lock_push(fresh)
    monkeypatch.setenv("HK_EDIT", str(root / "helper.py"))
    parsed_ = []
    parse = runexec.parse_output
    monkeypatch.setattr(
        runexec, "parse_output", lambda *a: parsed_.append(1) or parse(*a)
    )
    with pytest.raises(runner.RunError, match="helper.py.*changed"):
        go(root, tmp_path, pilot=False)
    assert parsed_ == []


@pytest.fixture
def importing_subject(fresh):
    """A parser that imports a module the protocol does not hold."""
    write(fresh.root, "lib/scoring.py", "SCALE = 1\n")
    parser_starts_with(fresh.root, "from lib import scoring  # noqa: F401\n")
    return fresh


def added(root, capsys):
    code = cli.main(["lock", "add", "speed", "--root", str(root)])
    return code, capsys.readouterr()


def test_lock_add_names_subject_code_that_scores(importing_subject, capsys):
    importing_subject.commit("project")
    code, said = added(importing_subject.root, capsys)
    assert code == 0
    warning = "scoring imports lib/scoring.py, which is in the subject hash"
    assert said.out.count("warning:") == 1 and warning in said.out
    record = json.loads(
        (importing_subject.root / "harness/locks/speed.json").read_text("utf-8")
    )
    assert record["scoring_imports"] == {
        "protocol": ["project_bench.py"],
        "subject": ["lib/scoring.py"],
    }


@pytest.mark.parametrize(
    "key", ['protocol_code = ["lib"]', "scoring_code_frozen = false"]
)
def test_scoring_code_in_the_protocol_needs_no_warning(importing_subject, capsys, key):
    edit(importing_subject.root, REMOTE, project(key))
    importing_subject.commit("project")
    code, said = added(importing_subject.root, capsys)
    assert code == 0 and ("warning:" in said.out) == key.endswith("false")


def test_broken_frozen_scoring_code_on_the_subject_side(importing_subject):
    edit(importing_subject.root, REMOTE, project("scoring_code_frozen = true"))
    importing_subject.commit("project")
    with pytest.raises(lock.LockError, match="lib/scoring.py.*subject hash"):
        lock.add(importing_subject.root, "speed")
    assert not (importing_subject.root / "harness/locks").exists()


def test_broken_scoring_code_frozen_that_is_not_a_bool(plain):
    root = plain()
    edit(root, REMOTE, project('scoring_code_frozen = "yes"'))
    assert any("'scoring_code_frozen' must be" in p for p in declare.check(root))


ADDS_PATH = "import sys\nsys.path.append(__file__.replace('project_bench.py', 'my-dir'))\n"
ADDS_PATH += "import sneaked  # noqa: F401,E402\n"


@pytest.fixture
def sneaking(fresh):
    parser_starts_with(fresh.root, ADDS_PATH)
    write(fresh.root, ".gitignore", "my-dir/\n")
    return fresh


def test_broken_untracked_module_in_a_hyphenated_directory(sneaking):
    write(sneaking.root, "my-dir/sneaked.py", "X = 1\n")
    sneaking.commit("project")
    with pytest.raises(lock.LockError, match="my-dir/sneaked.py"):
        lock.add(sneaking.root, "speed")


def test_broken_unheld_module_in_an_ignored_directory(sneaking):
    """The search skips it, so only the exit check can see the import."""
    edit(sneaking.root, REMOTE, project('ignore_dirs = ["my-dir"]'))
    write(sneaking.root, "my-dir/sneaked.py", "X = 1\n")
    sneaking.commit("project")
    with pytest.raises(lock.LockError, match="my-dir/sneaked.py.*neither hash"):
        lock.add(sneaking.root, "speed")


@pytest.mark.parametrize("lazily", [False, True])
def test_broken_unheld_module_stops_a_scored_run(sneaking, tmp_path, lazily):
    root = sneaking.root
    if lazily:  # imported only when an output is parsed
        text = (root / "project_bench.py").read_text("utf-8")
        text = text.replace(ADDS_PATH, "")
        (root / "project_bench.py").write_text(text, encoding="utf-8")
        head = "def parse(path: Path):\n"
        assert head in text
        inside = "".join(f"    {line}\n" for line in ADDS_PATH.splitlines())
        (root / "project_bench.py").write_text(
            text.replace(head, head + inside), encoding="utf-8"
        )
        edit(root, REMOTE, project('ignore_dirs = ["my-dir"]'))
        write(root, "my-dir/sneaked.py", "X = 1\n")
        commit_lock_push(sneaking)
    else:
        edit(root, REMOTE, project('ignore_dirs = ["my-dir"]'))
        write(root, "my-dir/sneaked.py", "X = 1\n")
        sneaking.commit("project")
        with pytest.MonkeyPatch.context() as elsewhere:  # as locked elsewhere
            elsewhere.setattr(held, "_unheld", lambda *args: None)
            lock.add(root, "speed")
        sneaking.commit("lock")
        sneaking.push()
    with pytest.raises(runner.RunError, match="my-dir/sneaked.py.*neither hash"):
        go(root, tmp_path, pilot=False)
