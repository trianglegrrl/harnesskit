"""Rulings on the first choices (SPEC sections 1 and 3)."""

import pytest

from harnesskit import declare, tokens


@pytest.mark.parametrize(
    "name, problem",
    [
        ("config-excluded-tool", "config oldtool-vcf: tool 'oldtool' is excluded"),
        ("per-sample-no-sample-files", "needs sample_files for the per-sample tool"),
        ("run-missing-bare-file", "cannot be classified: there is no such file"),
        ("prepare-output-template", "prepare uses unknown '{output}'"),
    ],
)
def test_broken_fixture_fails(project, name, problem):
    assert any(problem in found for found in declare.check(project(name)))


def test_the_passing_project_has_none_of_these(project):
    assert declare.check(project()) == []


def test_terms_that_begin_with_todo_are_a_placeholder(project):
    root = project()
    bench = root / "harness/bench.toml"
    text = bench.read_text(encoding="utf-8")
    bench.write_text(text.replace('"MIT (LICENSE)"', '"TODO: read it"'), encoding="utf-8")
    assert any("terms" in p for p in declare.load(root).placeholders)


@pytest.mark.parametrize("token", ["missing.py", "gone.tsv", "--db=absent.json", "x.vcf.gz"])
def test_a_bare_name_of_a_file_that_is_not_there(tmp_path, token):
    assert "no such file" in tokens.classify(tmp_path, token).problem


@pytest.mark.parametrize(
    "token", ["classify", "0.02", "17.2", "reftree-base@2.1", "{work}/lib", "{install}/bin/tool"]
)
def test_what_is_not_a_bare_file_name(tmp_path, token):
    assert tokens.classify(tmp_path, token) == tokens.Reference(None, "")
