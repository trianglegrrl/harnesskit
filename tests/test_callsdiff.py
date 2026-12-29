from pathlib import Path

import pytest

from harnesskit import callsdiff

TESTS = Path(__file__).parent
OLD = TESTS / "ok" / "calls" / "old.tsv"


def diff(new, ignore=("runtime",)):
    return callsdiff.diff(OLD, new, key="sample", ignore=ignore)


def table(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_ok_tables_do_not_differ_whatever_the_row_order():
    result = diff(TESTS / "ok" / "calls" / "new.tsv")
    assert (result.total, result.changes) == (2, ())


def test_broken_renamed_sample_is_an_error():
    with pytest.raises(callsdiff.CallsDiffError, match="S2.*only in old.*S2b"):
        diff(TESTS / "broken" / "calls-renamed-sample" / "new.tsv")


def test_broken_moved_call_is_reported():
    result = diff(TESTS / "broken" / "calls-moved-call" / "new.tsv")
    (change,) = result.changes
    assert result.total == 2
    assert change.old == ("S1", "H1")
    assert change.new == ("S1", "H1a")


def test_csv_against_tsv_and_column_order(tmp_path):
    new = table(tmp_path, "n.csv", 'call,sample,runtime\n"H1",S1,0\nU5,S2,0\n')
    assert diff(new).changes == ()


@pytest.mark.parametrize(
    "name, text, message",
    [
        ("n.txt", "sample\tcall\truntime\n", "must end in .tsv or .csv"),
        ("n.tsv", "", "no header row"),
        ("n.tsv", "id\tcall\truntime\nS1\tH1\t1\n", "no key column 'sample'"),
        ("n.tsv", "sample\tsample\nS1\tS1\n", "repeats a column name"),
        ("n.tsv", "sample\tcall\truntime\nS1\tH1\n", "line 2 has 2 fields"),
        ("n.tsv", "sample\tcall\truntime\nS1\tH1\t1\nS1\tH1\t1\n", "'S1' twice"),
        ("n.tsv", "sample\tcall\truntime\n\tH1\t1\n", "line 2 has an empty key"),
        ("n.tsv", "sample\truntime\nS1\t1\nS2\t1\n", "columns differ"),
        ("n.csv", 'sample,call,runtime\nS1,"H1,1\n', "not a readable table"),
    ],
)
def test_malformed_tables_are_errors(tmp_path, name, text, message):
    with pytest.raises(callsdiff.CallsDiffError, match=message):
        diff(table(tmp_path, name, text))


def test_an_ignored_column_must_exist():
    with pytest.raises(callsdiff.CallsDiffError, match="'runtme' is in neither"):
        diff(TESTS / "ok" / "calls" / "new.tsv", ignore=("runtme",))


def test_the_key_column_cannot_be_ignored():
    with pytest.raises(callsdiff.CallsDiffError, match="key column"):
        diff(TESTS / "ok" / "calls" / "new.tsv", ignore=("sample",))


def test_missing_file_is_an_error(tmp_path):
    with pytest.raises(callsdiff.CallsDiffError, match="not found"):
        diff(tmp_path / "absent.tsv")


def test_report():
    result = diff(TESTS / "broken" / "calls-moved-call" / "new.tsv")
    assert callsdiff.report(result) == [
        "2 calls, 1 differ",
        "  sample\tcall",
        "- S1\tH1",
        "+ S1\tH1a",
    ]
    same = diff(TESTS / "ok" / "calls" / "new.tsv")
    assert callsdiff.report(same) == ["2 calls, 0 differ"]


MOVED = TESTS / "broken" / "calls-moved-call" / "new.tsv"
EXPECTED = TESTS / "ok" / "calls" / "expected.txt"


def expecting(new, expect):
    result = diff(new)
    return result, callsdiff.compare_expected(result, callsdiff.read_expected(expect))


def test_the_expected_moves_match():
    result, outcome = expecting(MOVED, EXPECTED)
    assert (outcome.unexpected, outcome.unmoved, outcome.ok) == ((), (), True)


def test_broken_unexpected_and_missing_moves_are_named():
    folder = TESTS / "broken" / "calls-unexpected-move"
    result, outcome = expecting(folder / "new.tsv", folder / "expected.txt")
    assert (outcome.unexpected, outcome.unmoved, outcome.ok) == (("S2",), ("S3",), False)
    assert callsdiff.expected_report(outcome) == [
        "moved but not expected: S2",
        "expected but not moved: S3",
    ]


def test_nothing_moved_when_a_move_was_expected_is_a_failure():
    _, outcome = expecting(TESTS / "ok" / "calls" / "new.tsv", EXPECTED)
    assert (outcome.unmoved, outcome.ok) == (("S1",), False)


def test_an_empty_list_expects_no_move(tmp_path):
    empty = table(tmp_path, "e.txt", "# none\n\n")
    assert expecting(TESTS / "ok" / "calls" / "new.tsv", empty)[1].ok
    assert not expecting(MOVED, empty)[1].ok


@pytest.mark.parametrize(
    "text, message", [("S1\nS1\n", "'S1' twice"), (None, "not found")]
)
def test_a_bad_expect_file_is_an_error(tmp_path, text, message):
    path = tmp_path / "e.txt"
    if text:
        path.write_text(text, encoding="utf-8")
    with pytest.raises(callsdiff.CallsDiffError, match=message):
        callsdiff.read_expected(path)
