import dataclasses
import sys

import pytest

from harnesskit import codecheck, declare

BROKEN = {
    "two-primary-configs": ["reftree-2-betacall for speed-accuracy: 2 primary"],
    "no-primary-config": ["alphacall on cohort-vcf for speed-accuracy: 0 primary"],
    "excluded-tool-no-reason": ["tool oldtool: 'reason' is required"],
    "run-tool-missing-fields": [
        "tool betacall: 'artefact' is required",
        "tool betacall: 'settings_source' is required",
        "tool betacall: 'parser' is required",
        "tool betacall: 'timeout_s' is required",
    ],
    "config-undeclared-tree": [
        "config betacall-other: tree 'leaftree-9' is not declared"
    ],
    "config-unknown-tool-and-input": [
        "config betacall-other: tool 'ghost' is not declared",
        "config betacall-other: input 'nowhere' is not declared",
    ],
    "config-unknown-analysis": [
        "config betacall-other: analysis 'speed' is not declared"
    ],
    "config-missing-threads-and-repetitions": [
        "config betacall-other: 'threads' is required",
        "config betacall-other: 'repetitions' is required",
    ],
    "config-tool-not-in-input": [
        "config betacall-vcf: tool 'betacall' is not in the tools of input 'cohort-vcf'"
    ],
    "input-unknown-dataset-and-tool": [
        "input cohort-vcf: dataset 'gone' is not declared",
        "input cohort-vcf: tool 'ghost' is not declared",
    ],
    "max-no-call-out-of-range": ["'max_no_call' must be a number from 0 to 1"],
    "max-failed-out-of-range": ["'max_failed' must be a number from 0 to 1"],
    "no-no-call-limit": [
        "config alphacall-vcf: no 'max_no_call' here or in analysis speed-accuracy"
    ],
    "dataset-missing-files": [
        "dataset cohort: manifest file data/gone.sha256 does not exist",
        "dataset cohort: samples file data/gone.samples does not exist",
        "dataset cohort: pairs file data/gone.pairs does not exist",
    ],
    "input-and-wrapper-missing-files": [
        "input cohort-vcf: sample_files file data/gone.files does not exist",
        "tool betacall: wrapper file wrappers/gone.sh does not exist",
    ],
    "derived-dataset-incomplete": [
        "dataset cohort-thin: 'made_by' is required",
        "dataset cohort-thin: 'depths' is required",
        "dataset cohort-thin: 'seeds' is required",
    ],
    "derived-from-undeclared": ["dataset cohort-thin: dataset 'cohort-9' is not declared"],
    "adapted-tree-no-differences": [
        "tree reftree-2-betacall: 'differences' is required"
    ],
    "adapted-from-undeclared": [
        "tree reftree-2-betacall: tree 'reftree-9' is not declared"
    ],
    "scoring-tree-undeclared": [
        "analysis speed-accuracy: tree 'leaftree' is not declared"
    ],
    "analysis-no-inclusion-rule": [
        "analysis speed-accuracy: 'inclusion_rule' is required"
    ],
    "misspelt-key": [
        "bench.toml: unknown key 'subjects'",
        "analysis speed-accuracy: unknown key 'protocol_file'",
        "tree reftree-2-betacall: artefact: unknown key 'sha'",
        "dataset cohort: unknown key 'pilot_onyl'",
        "config betacall-other: unknown key 'thread'",
    ],
    "misspelt-truth-key": [
        "truth mother-child: shares: unknown key 'coed'",
        "truth lab-typing: unknown key 'cant_show'",
    ],
    "two-subjects": ["exactly one run tool needs subject = true; found 2"],
    "no-subject": ["exactly one run tool needs subject = true; found 0"],
    "subject-excluded": ["tool oldtool: an excluded tool cannot be the subject"],
    "subject-no-version": ["tool alphacall: 'version' or 'version_cmd' is required"],
    "tool-bad-output-and-invocation": [
        "'output' must be 'file', 'directory' or 'stdout'",
        "'invocation' must be 'batch' or 'per-sample'",
    ],
    "parser-bad-form": ["tool betacall: 'parser' must be 'module:function'"],
    "duplicate-config-id": ["config betacall-vcf: declared more than once"],
    "truth-empty-shares-no-reason": [
        "truth lab-typing: 'shares_reason' is required when 'shares' is empty"
    ],
    "truth-unknown-kind": ["truth lab-typing: 'kind' must be one of"],
    "truth-no-cannot-show": ["truth lab-typing: 'cannot_show' is required"],
}


def test_ok_project_has_no_problems(project):
    assert declare.check(project()) == []


def test_ok_project_parsers_import(project):
    before = list(sys.path)
    root = project()
    assert codecheck.bench_problems(root, declare.load(root)) == []
    assert sys.path == before
    assert "project_bench" not in sys.modules


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_broken_fixture_fails(project, name):
    problems = "\n".join(declare.check(project(name)))
    for expected in BROKEN[name]:
        assert expected in problems


def test_parser_import_is_checked_only_on_request(project):
    root = project("parser-not-importable")
    assert declare.check(root) == []
    problems = codecheck.bench_problems(root, declare.load(root))
    assert len(problems) == 1
    assert "project_bench:parse_nothing" in problems[0]


def test_load_returns_frozen_declarations(project):
    loaded = declare.load(project())
    tool = loaded.bench.tools[0]
    assert loaded.bench.subject is tool
    assert (tool.id, tool.version, tool.timeout_s) == ("alphacall", "1.0", 3600)
    config = loaded.bench.configs[0]
    assert (config.threads, config.repetitions, config.max_failed) == (1, 3, 0.0)
    assert config.values == {"tree_type": "flat"}
    assert loaded.bench.analyses[0].protocol_files == ("scorer.py", "truth_labels.tsv")
    assert [truth.id for truth in loaded.truths] == ["mother-child", "lab-typing"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        tool.id = "x"
    with pytest.raises(TypeError):
        config.values["tree_type"] = "x"


def test_self_consistency_is_a_truth_kind(project):
    root = project()
    path = root / "harness" / "truth.toml"
    text = path.read_text(encoding="utf-8")
    kind = 'self-consistency"\nconfig_pairs = [["betacall-other", "betacall-vcf"]]'
    text = text.replace('pair-consistency"', kind).replace("config_pairs = []\n", "")
    path.write_text(text, encoding="utf-8")
    assert declare.check(root) == []


def test_parser_source(project):
    root = project()
    found = declare.parser_source(root, "project_bench:parse_alphacall")
    assert found == root / "project_bench.py"
    assert declare.parser_source(root, "absent:parse") is None


@pytest.mark.parametrize("name", ["bench.toml", "truth.toml"])
def test_missing_and_malformed_files_raise(project, name):
    root = project()
    (root / "harness" / name).write_text("[[[", encoding="utf-8")
    with pytest.raises(declare.DeclareError, match=f"{name}: not valid TOML"):
        declare.check(root)
    (root / "harness" / name).unlink()
    with pytest.raises(declare.DeclareError, match=f"{name}: not found"):
        declare.check(root)


@pytest.mark.parametrize(
    "bench",
    ["tool = 3\n", "[tool]\nid = 'x'\n", "analysis = 'x'\n", "subject = 1\n"],
)
def test_wrong_shapes_are_reported_not_raised(project, bench):
    root = project()
    (root / "harness" / "bench.toml").write_text(bench, encoding="utf-8")
    assert declare.check(root)


def test_analysis_id_must_be_a_safe_file_name(project):
    root = project()
    path = root / "harness" / "bench.toml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("[analysis.speed-accuracy]", '[analysis."../x.2"]'),
        encoding="utf-8",
    )
    assert any("analysis ../x.2: '../x.2' cannot be a file name" in p for p in declare.check(root))
