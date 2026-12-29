"""Ids become file names: a run directory, a work directory, a per-sample
output. One rule says which ids may."""

import shutil
from pathlib import Path

import pytest

from harnesskit import declare, hashing, runner
from harnesskit.measure import PortableMeasurer

TESTS = Path(__file__).parent
BENCH = "harness/bench.toml"
REFUSED = "cannot be a file name"


def project(tmp_path, broken=None, ok="run-project"):
    root = tmp_path / "project"
    shutil.copytree(TESTS / "ok" / ok, root)
    if broken:
        assert (TESTS / "broken" / broken).is_dir()
        shutil.copytree(TESTS / "broken" / broken, root, dirs_exist_ok=True)
    return root


def edit(root, old, new, rel=BENCH):
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def outside(tmp_path):
    """What a run left beside the project and the results directory."""
    ours = (tmp_path / "project", tmp_path / "out" / "results")
    return sorted(
        p.relative_to(tmp_path).as_posix()
        for p in tmp_path.rglob("*")
        if not any(p.is_relative_to(o) or o.is_relative_to(p) for o in ours)
    )


def test_broken_a_config_id_cannot_write_outside_the_results(tmp_path):
    """It did: with the output on stdout, the run directory, its record and
    its output were written beside the results directory."""
    root = project(tmp_path, "id-config-climbs")
    with pytest.raises(runner.RunError, match=REFUSED):
        runner.run(
            root,
            "speed",
            tmp_path / "out/results",
            pilot=True,
            measurer=PortableMeasurer(),
        )
    assert outside(tmp_path) == []
    assert any("config" in p and REFUSED in p for p in declare.check(root))


def test_broken_a_sample_id_that_cannot_be_a_file_name(tmp_path):
    root = project(tmp_path, "id-sample-not-a-file-name")
    (found,) = [p for p in declare.check(root) if REFUSED in p]
    assert found.startswith("data/cohort.samples: '-S2'")


@pytest.mark.parametrize(
    "bad",
    ["../x", "a/b", "a\\\\b", ".", "..", ".hidden", "-x", "a b", "a:b", "é", "a" * 101],
)
def test_no_sample_id_outside_the_pattern(tmp_path, bad):
    root = project(tmp_path)
    name = bad.replace("\\\\", "\\")
    (root / "data/cohort.samples").write_text(f"S1\n{name}\n", encoding="utf-8")
    assert any(REFUSED in p for p in declare.check(root))


@pytest.mark.parametrize(
    "old",
    [
        'id = "pt"',
        'id = "subject"',
        'id = "cohort"',
        'id = "cohort-in"',
        'id = "main"',
    ],
)
def test_every_kind_of_id_is_held_to_it(tmp_path, old):
    root = project(tmp_path)
    edit(root, old, old.replace('id = "', 'id = "../'))
    assert any(REFUSED in p for p in declare.check(root))


@pytest.mark.parametrize(
    ("header", "row"),
    [
        ("[[truth]]", 'id = "../lab"'),
        ("[[converter]]", 'id = "../made"'),
    ],
)
def test_truth_and_converter_ids_are_held_to_it(tmp_path, header, row):
    root = project(tmp_path)
    rel = "harness/truth.toml" if header == "[[truth]]" else BENCH
    path = root / rel
    path.write_text(f"{path.read_text('utf-8')}\n{header}\n{row}\n", encoding="utf-8")
    assert any(row.split('"')[1] in p and REFUSED in p for p in declare.check(root))


@pytest.mark.parametrize("bad", ["a.b", "_a", "../a"])
def test_an_analysis_id_also_takes_no_dot_and_starts_plainly(tmp_path, bad):
    """A lock is <analysis>.<n>.json: a dot would be read as a lock's number."""
    root = project(tmp_path)
    edit(root, "[analysis.speed]", f'[analysis."{bad}"]')
    edit(root, 'analysis = ["speed"]', f'analysis = ["{bad}"]')
    assert any(p.startswith(f"analysis {bad}:") for p in declare.check(root))


def test_ids_with_dots_and_underscores_pass(tmp_path):
    root = project(tmp_path)
    edit(root, 'id = "main"', f'id = "_hg3-2.4_{"a" * 89}"')
    (root / "data/cohort.samples").write_text("HG00096.1\nNA_1-a\n9\n", encoding="utf-8")
    assert declare.check(root) == []


def test_a_sample_file_that_is_not_text_is_a_problem(tmp_path):
    root = project(tmp_path)
    (root / "data/cohort.samples").write_bytes(b"S1\n\xff\n")
    assert any("data/cohort.samples: not readable text" in p for p in declare.check(root))


def test_samples_whose_ids_differ_after_a_dot_keep_their_own_logs(tmp_path):
    root = project(tmp_path)
    names = ("NA.1", "NA.2")
    edit(root, "timeout_s = 30", 'timeout_s = 30\ninvocation = "per-sample"')
    edit(
        root,
        'manifest = "data/cohort.sha256"\n\n[[config]]',
        'manifest = "data/per.sha256"\nsample_files = "data/files.tsv"\n\n[[config]]',
    )

    def write(rel, text):
        (root / rel).write_text(text, encoding="utf-8")

    write("data/cohort.samples", "".join(f"{n}\n" for n in names))
    write("data/files.tsv", "".join(f"{n}\t{n}.txt\n" for n in names))
    for name in names:
        write(f"data/{name}.txt", f"{name}\n")
    hashes = {n: hashing.sha256_file(root / f"data/{n}.txt") for n in names}
    write("data/per.sha256", "".join(f"{h}  {n}.txt\n" for n, h in hashes.items()))
    old = hashing.sha256_file(root / "tools/model.txt")
    write("tools/model.txt", "".join(f"{n}\tCALL-{n}\n" for n in names))
    edit(root, old, hashing.sha256_file(root / "tools/model.txt"))
    classifier = root / "tools/classifier.py"
    write(
        "tools/classifier.py",
        classifier.read_text("utf-8") + "print(samples[0], file=sys.stderr)\n",
    )
    # logs are kept for a pilot only on a pilot_only dataset
    edit(root, "public = true", "public = true\npilot_only = true")
    results = tmp_path / "out/results"
    measurer = PortableMeasurer()
    summary = runner.run(root, "speed", results, pilot=True, measurer=measurer)
    assert summary.failed == 0
    logs = results / "runs/001-main-r1/out/logs"
    for name in names:
        assert (logs / f"{name}.stderr").read_text("utf-8").strip() == name


def test_broken_two_sample_ids_that_differ_only_in_case(tmp_path):
    root = project(tmp_path, "id-samples-differ-in-case")
    (found,) = [p for p in declare.check(root) if "only in case" in p]
    assert found.startswith("data/cohort.samples: 'S1' and 's1' differ only in case")


@pytest.mark.parametrize(
    ("header", "kind", "rel"),
    [
        ("[[tree]]", "tree", BENCH),
        ("[[tool]]", "tool", BENCH),
        ("[[converter]]", "converter", BENCH),
        ("[[dataset]]", "dataset", BENCH),
        ("[[input]]", "input", BENCH),
        ("[[config]]", "config", BENCH),
        ("[[truth]]", "truth", "harness/truth.toml"),
    ],
)
def test_broken_two_ids_of_a_kind_that_differ_only_in_case(tmp_path, header, kind, rel):
    root = project(tmp_path)
    path = root / rel
    added = f'\n{header}\nid = "Twin"\n\n{header}\nid = "tWin"\n'
    path.write_text(path.read_text("utf-8") + added, encoding="utf-8")
    said = f"{kind} 'Twin' and 'tWin' differ only in case"
    assert any(p.startswith(said) for p in declare.check(root))


def test_broken_two_analysis_ids_that_differ_only_in_case(tmp_path):
    root = project(tmp_path)
    path = root / BENCH
    added = '\n[analysis.SPEED]\ninclusion_rule = "none"\n'
    path.write_text(path.read_text("utf-8") + added, encoding="utf-8")
    said = "analysis 'speed' and 'SPEED' differ only in case"
    assert any(p.startswith(said) for p in declare.check(root))


def test_the_same_id_in_two_kinds_is_no_clash(tmp_path):
    root = project(tmp_path)
    edit(root, 'id = "main"', 'id = "Subject"')  # the tool is "subject"
    assert declare.check(root) == []


@pytest.mark.parametrize(
    ("broken", "problem"),
    [
        ("samples-listed-twice", "'S1' is listed more than once"),
        ("samples-none", "lists no sample id"),
    ],
)
def test_broken_a_sample_list_a_run_would_refuse(tmp_path, broken, problem):
    """bench check and lock add say it, before a new lock is needed."""
    root = project(tmp_path, broken)
    found = [p for p in declare.check(root) if p.startswith("data/cohort.samples")]
    assert found == [f"data/cohort.samples: {problem}"]
