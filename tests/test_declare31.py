"""Draft 3.1: placeholders, resources, templates, scripts and truth fields."""

import hashlib

import pytest

from harnesskit import artefacts, cli, declare, hashing, lock
from harnesskit.declare_model import Artefact

BROKEN = {
    "script-only-in-run": [
        "tool betacall: run names scripts/convert.sh, which is not hashed",
        "tool betacall: run names scripts/gone.py, which is not hashed",
    ],
    "unknown-template": [
        "config betacall-vcf: run uses unknown '{inptu}'",
        "config betacall-vcf: run uses unknown '{resource:nothing}'",
    ],
    "value-shadows-template": [
        "config alphacall-vcf: value 'tree' is the name of a template"
    ],
    "artefact-sha-and-manifest": [
        "tool betacall: artefact: needs a 'sha256' or a 'manifest', not both"
    ],
    "resource-incomplete": [
        "tool betacall: manifest file tools/gone.sha256 does not exist",
        "tool betacall: resource #2: 'id' is required",
        "tool betacall: resource #2: needs a 'sha256' or a 'manifest', not both",
    ],
    "manifest-wrong-shape": ["sha256sum format"],
    "pair-kind-without-pairs": ["truth mother-child: 'pairs' is required"],
    "self-consistency-configs": [
        "truth mother-child: a config pair needs two different configurations",
        "truth mother-child: config 'ghost' is not declared",
        "truth mother-child: 'alphacall-vcf' and 'betacall-vcf' are of different tools",
    ],
}


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_broken_fixture_fails(project, name):
    problems = "\n".join(declare.check(project(name)))
    for expected in BROKEN[name]:
        assert expected in problems


def test_placeholders_are_listed_apart_and_nothing_else_is_said(project):
    loaded = declare.load(project("placeholders"))
    assert loaded.problems == ()
    assert loaded.placeholders == (
        'tree reftree-2: artefact.sha256 = "TODO"',
        'tool betacall: runtime = ""',
        'tool betacall: terms = "TODO: read the licence"',
        'dataset cohort-thin: depths[0] = "TODO"',
    )


def without_unused(out):
    """The passing project declares keys with no effect, and is warned of them."""
    kept = [line for line in out.splitlines(True) if "has no effect" not in line]
    return "".join(kept)


def test_bench_check_counts_placeholders(project, on_path, capsys):
    on_path("java")
    root = str(project("placeholders"))
    assert cli.main(["bench", "check", "--root", root]) == 1
    out = without_unused(capsys.readouterr().out)
    assert out.startswith("placeholders:\n  tree reftree-2")
    assert out.endswith("bench check: 4 placeholders, 0 problems\n")


def test_placeholders_follow_the_absent_launcher_warning(project, on_path, capsys):
    on_path()
    root = str(project("placeholders"))
    assert cli.main(["bench", "check", "--root", root]) == 1
    out = without_unused(capsys.readouterr().out)
    warning = "warning: launcher java is not found on PATH\n"
    assert out.startswith(f"{warning}placeholders:\n  tree reftree-2")
    assert out.endswith("bench check: 4 placeholders, 0 problems\n")


@pytest.mark.parametrize("name", ["run-tool-empty-terms", "tree-empty-terms"])
def test_empty_terms_are_a_placeholder(project, name):
    loaded = declare.load(project(name))
    assert any("terms = " in item for item in loaded.placeholders)


def test_broken_placeholder_stops_lock_add(repo):
    repo.overlay("lock-placeholder")
    repo.commit("half written")
    with pytest.raises(lock.LockError, match="1 placeholder.*betacall: terms"):
        lock.add(repo.root, "speed-accuracy")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def directory(tmp_path):
    (tmp_path / "lib" / "sub").mkdir(parents=True)
    (tmp_path / "lib" / "a").write_text("1", encoding="utf-8")
    (tmp_path / "lib" / "sub" / "b").write_text("2", encoding="utf-8")
    (tmp_path / "lib.sha256").write_text(
        f"{sha('1')}  a\n{sha('2')}  sub/b\n", encoding="utf-8"
    )
    return Artefact(path="lib", sha256="", manifest="lib.sha256")


def test_a_directory_artefact_matches_its_manifest(tmp_path):
    artefact = directory(tmp_path)
    assert artefacts.problems(tmp_path, artefact) == []
    assert artefacts.digest(tmp_path, artefact) == hashing.sha256_file(
        tmp_path / "lib.sha256"
    )


@pytest.mark.parametrize(
    "rel, text, problem",
    [
        ("lib/a", "changed", "lib/a: changed"),
        ("lib/planted.py", "x", "lib/planted.py: not in the manifest"),
        ("lib/sub/b", None, "lib/sub/b: missing"),
    ],
)
def test_a_directory_artefact_that_differs(tmp_path, rel, text, problem):
    artefact = directory(tmp_path)
    if text is None:
        (tmp_path / rel).unlink()
    else:
        (tmp_path / rel).write_text(text, encoding="utf-8")
    assert artefacts.problems(tmp_path, artefact) == [problem]


def test_a_link_in_a_directory_artefact_must_be_listed(tmp_path):
    artefact = directory(tmp_path)
    (tmp_path / "lib" / "link").symlink_to(tmp_path)
    assert artefacts.problems(tmp_path, artefact) == ["lib/link: not in the manifest"]


def test_a_file_artefact(tmp_path):
    (tmp_path / "f").write_text("1", encoding="utf-8")
    assert artefacts.problems(tmp_path, Artefact("f", sha("1"))) == []
    assert artefacts.problems(tmp_path, Artefact("f", sha("2"))) == ["f: changed"]
    assert artefacts.problems(tmp_path, Artefact("g", sha("2"))) == ["g: missing"]


def test_a_directory_subject_is_locked_by_its_manifest(repo):
    bench = repo.root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    old = text[text.index('artefact = { path = "tools/subject.bin"') :].splitlines()[0]
    new = 'artefact = { path = "tools/build", manifest = "tools/build.sha256" }'
    bench.write_text(text.replace(old, new), encoding="utf-8")
    (repo.root / "tools/build").mkdir()
    (repo.root / "tools/build/main").write_text("1", encoding="utf-8")
    (repo.root / "tools/build.sha256").write_text(f"{sha('1')}  main\n", encoding="utf-8")
    repo.commit("directory subject")
    lock.add(repo.root, "speed-accuracy")
    assert lock.verify(repo.root, "speed-accuracy").summary == "ok"
    (repo.root / "tools/build/main").write_text("2", encoding="utf-8")
    result = lock.verify(repo.root, "speed-accuracy")
    assert result.changes == ("subject: artefact_sha256",)


def test_resources_and_pairs_are_in_the_protocol(repo):
    bench = repo.root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    terms = 'terms = "MIT (LICENSE in the release archive)"'
    resource = f'resources = [ {{ id = "lib", path = "lib", sha256 = "{"d" * 64}" }} ]'
    bench.write_text(text.replace(terms, f"{terms}\n{resource}"), encoding="utf-8")
    repo.commit("a resource")
    lock.add(repo.root, "speed-accuracy")
    bench.write_text(
        bench.read_text(encoding="utf-8").replace("d" * 64, "e" * 64), encoding="utf-8"
    )
    changes = lock.verify(repo.root, "speed-accuracy").changes
    assert "protocol: resource tool betacall: lib" in changes
