import pytest

from harnesskit import methodlog

BROKEN = {
    "log-numbering-gap": "entry 3: expected number 2",
    "log-unknown-truth": "entry 2: truth id 'father-son' is not in truth.toml",
    "log-unknown-analysis": "entry 2: analysis 'memory' is not in bench.toml",
    "log-missing-field": "entry 2: field 'Reason' is missing or empty",
    "log-date-backwards": "entry 2: date 2026-12-19 is earlier than entry 1",
    "log-after-result-not-yes-or-no": "entry 2: 'After a result' must be yes or no",
}


def entry(number, analysis="a", date="2026-01-01", extra=""):
    return (
        f"## {number}. Title ({date})\n**Analysis:** {analysis}\n**Plan:** new\n"
        f"**Now:** run\n**Reason:** why\n**Known before the change:** nothing\n"
        f"**Truth:** none\n**Pass mark:** none\n**After a result:** no\n{extra}"
    )


def test_ok_project_log_passes(project):
    assert methodlog.check(project()) == []


@pytest.mark.parametrize("name", sorted(BROKEN))
def test_broken_fixture_fails(project, name):
    assert methodlog.check(project(name)) == [BROKEN[name]]


def test_numbering_must_start_at_one():
    assert methodlog.problems(entry(2), None, None) == ["entry 2: expected number 1"]


def test_impossible_date_and_malformed_heading():
    assert methodlog.problems(entry(1, date="2026-02-30"), None, None) == [
        "entry 1: 2026-02-30 is not a date"
    ]
    found = methodlog.problems("## Notes\n", None, None)
    assert found[0].startswith("line 1: not an entry heading")


def test_an_empty_log_is_a_problem():
    assert methodlog.problems("# Method log\n", None, None) == ["no entries"]


def test_fields_may_continue_and_code_fences_are_skipped():
    text = entry(1).replace(
        "**Now:** run\n", "**Now:**\nrun it\n\n```\n## not a heading\n```\n"
    )
    assert methodlog.problems(text, None, None) == []
    (parsed,) = methodlog.parse(text)
    assert parsed.fields["Now"].startswith("run it")


def test_repeated_field_is_reported():
    text = entry(1, extra="**Plan:** other\n")
    assert methodlog.problems(text, None, None) == [
        "entry 1: field 'Plan' appears twice"
    ]


def test_entries_text_is_exact_and_unmoved_by_later_entries():
    first, other = entry(1, "a"), entry(2, "b")
    third = entry(3, "a")
    assert methodlog.entries_text(first, "a") == first
    assert methodlog.entries_text(first + "\n" + other, "a") == first
    both = first + "\n" + other + "\n" + third
    assert methodlog.entries_text(both, "a") == first + "\n" + third
    assert methodlog.entries_text(both, "absent") == ""
    assert methodlog.entry_numbers(both, "a") == (1, 3)


def test_missing_log_raises(tmp_path):
    with pytest.raises(methodlog.MethodLogError, match="METHOD_LOG.md: not found"):
        methodlog.check(tmp_path)


def test_ids_are_not_checked_without_the_toml_files(tmp_path):
    (tmp_path / "METHOD_LOG.md").write_text(entry(1, "anything"), encoding="utf-8")
    assert methodlog.check(tmp_path) == []
