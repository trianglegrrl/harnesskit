"""calls.tsv holds a row to a line, its fields apart by tabs."""

import json

import pytest

from harnesskit import parsed

SAID = "parser returned a tab or a line break in a row"
BREAKS = ["\t", "\n", "\r", "\r\n", "\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029"]


def refused(row, declared=("S1",)):
    with pytest.raises(parsed.ParsedError) as raised:
        parsed.rows_from([row], declared)
    return str(raised.value)


@pytest.mark.parametrize("mark", BREAKS)
@pytest.mark.parametrize("form", ["{0}H1", "H{0}1", "H1{0}"])
def test_broken_call_holding_a_break_is_refused_and_not_quoted(mark, form):
    assert refused(("S1", "call", form.format(mark))) == f"{SAID}: S1"


@pytest.mark.parametrize("mark", BREAKS)
def test_broken_id_holding_a_break_is_refused_and_not_named(mark):
    assert refused((f"S1{mark}", "call", "H1")) == SAID


def test_broken_an_undeclared_id_is_not_named():
    assert refused(("OTHER", "call", "H1\n")) == SAID


def test_ok_rows_with_spaces_are_taken():
    raw = [("S 1", "call", "H1 a"), ("S2", "no-call", None)]
    assert [r.call for r in parsed.rows_from(raw)] == ["H1 a", None]


def test_broken_parser_that_keeps_the_line_end_fails_the_pilot(benched):
    _, results = benched("parser-line-break-in-call", pilot=True)
    record = json.loads(next(results.glob("runs/001-*/record.json")).read_text("utf-8"))
    assert (record["status"], record["reason"]) == ("failed", f"{SAID}: S3")
